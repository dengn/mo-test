package main

import (
	"bufio"
	"encoding/json"
	"fmt"
	"os"
	"sync"
)

func serve(op func(string, int) error) {
	in := bufio.NewScanner(os.Stdin)
	var jobs sync.WaitGroup
	var output sync.Mutex
	for in.Scan() {
		var args []json.RawMessage
		if err := json.Unmarshal(in.Bytes(), &args); err != nil || len(args) != 3 {
			panic("invalid request")
		}
		var seq, id int
		var kind string
		if json.Unmarshal(args[0], &seq) != nil || json.Unmarshal(args[1], &kind) != nil || json.Unmarshal(args[2], &id) != nil {
			panic("invalid request fields")
		}
		jobs.Add(1)
		go func(seq, id int, kind string) {
			defer jobs.Done()
			err := op(kind, id)
			msg := []any{seq, err == nil}
			if err != nil {
				msg = append(msg, err.Error())
			}
			data, _ := json.Marshal(msg)
			output.Lock()
			fmt.Printf("MO_BENCH %s\n", data)
			output.Unlock()
		}(seq, id, kind)
	}
	jobs.Wait()
}
