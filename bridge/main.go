// Local IPC entry point for the pinned upstream IPATool. Build inside its source tree.
// Credentials travel through stdin, never Windows process command-line arguments.
package main

import (
	"encoding/json"
	"fmt"
	"github.com/majd/ipatool/v2/cmd"
	"io"
	"os"
)

func main() {
	var args []string
	if err := json.NewDecoder(io.LimitReader(os.Stdin, 1024*1024)).Decode(&args); err != nil || len(args) == 0 {
		fmt.Fprintln(os.Stderr, "Invalid IPC request")
		os.Exit(2)
	}
	os.Args = append([]string{"ipatool"}, args...)
	os.Exit(cmd.Execute())
}
