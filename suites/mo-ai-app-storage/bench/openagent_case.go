package main

import (
	"database/sql"
	"encoding/json"
	"fmt"
	_ "github.com/go-sql-driver/mysql"
	"github.com/the-open-agent/openagent/object/storefavorite"
	sqlite "modernc.org/sqlite"
	"os"
	"time"
	"xorm.io/xorm"
)

func main() {
	sql.Register("sqlite3", &sqlite.Driver{})
	engine, err := xorm.NewEngine(os.Args[1], os.Getenv("OPENAGENT_CASE_DSN"))
	must(err)
	defer engine.Close()
	if os.Args[2] == "warm" {
		must(engine.Sync2(&storefavorite.StoreFavorite{}))
		seq := 0
		toggle := func(user, kind, name string, expected bool) {
			seq++
			result, err := storefavorite.Toggle(engine, user, kind, "local", name, func() string { return fmt.Sprintf("%024d", seq) }, func() string { return time.Now().UTC().Format(time.RFC3339Nano) })
			must(err)
			if result != expected {
				panic("unexpected toggle")
			}
		}
		toggle("u1", "star", "摘要", true)
		toggle("u1", "watch", "摘要", true)
		toggle("u2", "star", "摘要", true)
		toggle("u1", "star", "摘要", false)
		toggle("u1", "star", "其他智能体", true)
	} else {
		var out []bool
		for _, v := range [][]string{{"u1", "star", "摘要"}, {"u1", "watch", "摘要"}, {"u2", "star", "摘要"}, {"u1", "star", "其他智能体"}} {
			fav, err := storefavorite.Get(engine, v[0], v[1], "local", v[2])
			must(err)
			out = append(out, fav != nil)
		}
		data, err := json.Marshal(out)
		must(err)
		if string(data) != "[false,true,true,true]" {
			panic(string(data))
		}
		must(os.WriteFile(os.Args[3], data, 0600))
	}
}
func must(err error) {
	if err != nil {
		panic(err)
	}
}
