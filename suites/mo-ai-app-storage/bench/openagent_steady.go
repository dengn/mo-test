package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	_ "github.com/go-sql-driver/mysql"
	"github.com/the-open-agent/openagent/object/storefavorite"
	"os"
	"sync"
	"time"
	"xorm.io/xorm"
)

func main() {
	db, err := xorm.NewEngine("mysql", os.Getenv("OPENAGENT_CASE_DSN"))
	if err != nil {
		panic(err)
	}
	defer db.Close()
	if os.Getenv("BENCH_INIT") == "1" {
		if err = db.Sync2(&storefavorite.StoreFavorite{}); err != nil {
			panic(err)
		}
	}
	scanner := bufio.NewScanner(os.Stdin)
	var workers sync.WaitGroup
	var output sync.Mutex
	for scanner.Scan() {
		var cmd []json.RawMessage
		if err = json.Unmarshal(scanner.Bytes(), &cmd); err != nil || len(cmd) != 3 {
			panic("invalid request")
		}
		var seq, id int
		var method string
		json.Unmarshal(cmd[0], &seq)
		json.Unmarshal(cmd[1], &method)
		json.Unmarshal(cmd[2], &id)
		workers.Add(1)
		go func(seq, id int, method string) {
			defer workers.Done()
			key := fmt.Sprintf("agent-%d", id)
			var problem error
			if method == "write" {
				var added bool
				added, problem = storefavorite.Toggle(db, "synthetic", "star", "local", key, func() string { return key }, func() string { return time.Now().UTC().Format(time.RFC3339Nano) })
				if problem == nil && !added {
					problem = fmt.Errorf("acknowledged toggle removed existing favorite")
				}
			} else {
				row, e := storefavorite.Get(db, "synthetic", "star", "local", key)
				problem = e
				if problem == nil && (row == nil || row.StoreName != key || row.Type != "star") {
					problem = fmt.Errorf("favorite mismatch %s", key)
				}
			}
			response := []any{seq, problem == nil}
			if problem != nil {
				response = append(response, problem.Error())
			}
			data, _ := json.Marshal(response)
			output.Lock()
			fmt.Printf("MO_BENCH %s\n", data)
			output.Unlock()
		}(seq, id, method)
	}
	workers.Wait()
}
