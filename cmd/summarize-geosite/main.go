// summarize-geosite drops domain/full rules already covered by a broader
// domain rule in the same geosite tag.
//
// v2fly polishList keeps attributed children (for example adfox.ru:@ads)
// when the parent has no attributes (ru). For an unfiltered tag such as
// geosite:category-ru those children never change the match set, so they
// are removed here. Attribute-filtered lists are published as separate tags
// (category-ads) and are summarized independently.
package main

import (
	"flag"
	"fmt"
	"log"
	"os"
	"sort"
	"strings"

	routercommon "github.com/v2fly/v2ray-core/v5/app/router/routercommon"
	"google.golang.org/protobuf/proto"
)

func main() {
	input := flag.String("input", "dist/geosite-compact.dat", "input geosite dat")
	output := flag.String("output", "", "output geosite dat (default: overwrite input)")
	flag.Parse()
	if *output == "" {
		*output = *input
	}

	raw, err := os.ReadFile(*input)
	if err != nil {
		log.Fatalf("read %s: %v", *input, err)
	}
	var list routercommon.GeoSiteList
	if err := proto.Unmarshal(raw, &list); err != nil {
		log.Fatalf("unmarshal geosite: %v", err)
	}

	for _, site := range list.Entry {
		before := len(site.Domain)
		site.Domain = summarize(site.Domain)
		fmt.Printf("%s: %d -> %d (removed %d)\n", site.CountryCode, before, len(site.Domain), before-len(site.Domain))
	}

	out, err := proto.Marshal(&list)
	if err != nil {
		log.Fatalf("marshal geosite: %v", err)
	}
	if err := os.WriteFile(*output, out, 0o644); err != nil {
		log.Fatalf("write %s: %v", *output, err)
	}
}

func summarize(domains []*routercommon.Domain) []*routercommon.Domain {
	type key struct {
		typ   routercommon.Domain_Type
		value string
	}
	merged := make(map[key]*routercommon.Domain, len(domains))
	order := make([]key, 0, len(domains))

	for _, d := range domains {
		if d == nil {
			continue
		}
		value := d.Value
		if d.Type != routercommon.Domain_Regex {
			value = strings.ToLower(strings.TrimSpace(value))
		}
		k := key{typ: d.Type, value: value}
		if prev, ok := merged[k]; ok {
			prev.Attribute = mergeAttrs(prev.Attribute, d.Attribute)
			continue
		}
		cp := proto.Clone(d).(*routercommon.Domain)
		cp.Value = value
		merged[k] = cp
		order = append(order, k)
	}

	parents := make(map[string]struct{})
	for k := range merged {
		if k.typ == routercommon.Domain_RootDomain {
			parents[k.value] = struct{}{}
		}
	}

	kept := make([]*routercommon.Domain, 0, len(order))
	for _, k := range order {
		d := merged[k]
		if coveredByParent(d, parents) {
			continue
		}
		kept = append(kept, d)
	}

	sort.Slice(kept, func(i, j int) bool {
		if kept[i].Type != kept[j].Type {
			return kept[i].Type < kept[j].Type
		}
		return kept[i].Value < kept[j].Value
	})
	return kept
}

func coveredByParent(d *routercommon.Domain, parents map[string]struct{}) bool {
	switch d.Type {
	case routercommon.Domain_Full:
		// domain:example.com already matches example.com and its subdomains.
		return hasParent(d.Value, parents, true)
	case routercommon.Domain_RootDomain:
		return hasParent(d.Value, parents, false)
	default:
		return false
	}
}

// hasParent reports whether value is equal to or a subdomain of a parent rule.
// includeSelf is used for full: rules, which are redundant when the same name
// already exists as a domain rule.
func hasParent(value string, parents map[string]struct{}, includeSelf bool) bool {
	parts := strings.Split(value, ".")
	start := 1
	if includeSelf {
		start = 0
	}
	for i := start; i < len(parts); i++ {
		cand := strings.Join(parts[i:], ".")
		if cand == "" {
			continue
		}
		if _, ok := parents[cand]; ok {
			return true
		}
	}
	return false
}

func mergeAttrs(a, b []*routercommon.Domain_Attribute) []*routercommon.Domain_Attribute {
	seen := make(map[string]struct{}, len(a)+len(b))
	out := make([]*routercommon.Domain_Attribute, 0, len(a)+len(b))
	for _, attr := range append(append([]*routercommon.Domain_Attribute{}, a...), b...) {
		if attr == nil || attr.Key == "" {
			continue
		}
		if _, ok := seen[attr.Key]; ok {
			continue
		}
		seen[attr.Key] = struct{}{}
		out = append(out, attr)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Key < out[j].Key })
	return out
}
