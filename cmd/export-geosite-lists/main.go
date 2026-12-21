// export-geosite-lists writes geosite tags as explicit rules.
//
// v2fly treats a bare name as a domain/suffix rule, so yandex.com does not
// need a domain: prefix. First-level names such as ru and yandex are written
// as domain:ru and domain:yandex so they are not read as a single hostname.
// full:, keyword: and regexp: keep their prefixes. Broader rules come first.
package main

import (
	"bufio"
	"encoding/json"
	"flag"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"sort"
	"strings"

	routercommon "github.com/v2fly/v2ray-core/v5/app/router/routercommon"
	"google.golang.org/protobuf/proto"
)

func main() {
	input := flag.String("input", "dist/geosite-compact.dat", "geosite dat")
	outDir := flag.String("out", "dist/text", "output directory")
	prefix := flag.String("prefix", "geosite-compact", "output file prefix")
	tagsFlag := flag.String("tags", "private,category-ru,category-ads,category-ip-check", "comma-separated tags")
	flag.Parse()

	raw, err := os.ReadFile(*input)
	if err != nil {
		log.Fatalf("read %s: %v", *input, err)
	}
	var list routercommon.GeoSiteList
	if err := proto.Unmarshal(raw, &list); err != nil {
		log.Fatalf("unmarshal: %v", err)
	}

	want := map[string]struct{}{}
	for _, tag := range strings.Split(*tagsFlag, ",") {
		tag = strings.ToLower(strings.TrimSpace(tag))
		if tag != "" {
			want[tag] = struct{}{}
		}
	}

	if err := os.MkdirAll(*outDir, 0o755); err != nil {
		log.Fatalf("mkdir: %v", err)
	}

	found := map[string]struct{}{}
	for _, site := range list.Entry {
		tag := strings.ToLower(site.CountryCode)
		if _, ok := want[tag]; !ok {
			continue
		}
		rules := formatRules(site.Domain)
		base := filepath.Join(*outDir, *prefix+"_"+tag)
		if err := writeText(base+".txt", rules); err != nil {
			log.Fatalf("write txt: %v", err)
		}
		if err := writeJSON(base+".json", rules); err != nil {
			log.Fatalf("write json: %v", err)
		}
		fmt.Printf("%s: %d rules\n", tag, len(rules))
		found[tag] = struct{}{}
	}
	for tag := range want {
		if _, ok := found[tag]; !ok {
			log.Fatalf("tag %q not found in %s", tag, *input)
		}
	}
}

type rule struct {
	kind  string
	value string
	line  string
}

func formatRules(domains []*routercommon.Domain) []string {
	rules := make([]rule, 0, len(domains))
	for _, d := range domains {
		if d == nil || d.Value == "" {
			continue
		}
		kind := "domain"
		switch d.Type {
		case routercommon.Domain_Full:
			kind = "full"
		case routercommon.Domain_Plain:
			kind = "keyword"
		case routercommon.Domain_Regex:
			kind = "regexp"
		}
		line := d.Value
		if kind != "domain" || !strings.Contains(d.Value, ".") {
			line = kind + ":" + d.Value
		}
		rules = append(rules, rule{
			kind:  kind,
			value: d.Value,
			line:  line,
		})
	}
	sort.Slice(rules, func(i, j int) bool {
		ri, rj := rank(rules[i]), rank(rules[j])
		if ri != rj {
			return ri < rj
		}
		li, lj := labelCount(rules[i]), labelCount(rules[j])
		if li != lj {
			return li < lj
		}
		return rules[i].line < rules[j].line
	})
	out := make([]string, len(rules))
	for i, r := range rules {
		out[i] = r.line
	}
	return out
}

func rank(r rule) int {
	switch r.kind {
	case "domain":
		return 0
	case "full":
		return 1
	case "keyword":
		return 2
	default:
		return 3
	}
}

func labelCount(r rule) int {
	if r.kind != "domain" && r.kind != "full" {
		return 0
	}
	return strings.Count(r.value, ".") + 1
}

func writeText(path string, rules []string) error {
	f, err := os.Create(path)
	if err != nil {
		return err
	}
	defer f.Close()
	w := bufio.NewWriter(f)
	for _, line := range rules {
		if _, err := fmt.Fprintln(w, line); err != nil {
			return err
		}
	}
	return w.Flush()
}

func writeJSON(path string, rules []string) error {
	data, err := json.MarshalIndent(rules, "", "  ")
	if err != nil {
		return err
	}
	data = append(data, '\n')
	return os.WriteFile(path, data, 0o644)
}
