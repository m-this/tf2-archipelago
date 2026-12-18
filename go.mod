module github.com/m-this/tf2-archipelago

go 1.27.5

require (
	buf.build/gen/go/bufbuild/protovalidate/protocolbuffers/go v1.36.12-20261204210525-474a40234d2e.2
	connectrpc.com/connect v1.21.1
	connectrpc.com/grpchealth v1.5.0
	connectrpc.com/validate v0.9.0
	fyne.io/systray v1.12.2
	github.com/coder/websocket v1.8.17
	github.com/m-this/tf2-mvm-bots-go v0.19.4
	go.yaml.in/yaml/v3 v3.0.6
	golang.org/x/sys v0.51.0
	google.golang.org/protobuf v1.36.12
)

require (
	buf.build/go/protovalidate v1.4.1 // indirect
	cel.dev/cel-go v0.33.5 // indirect
	cel.dev/expr v0.27.0 // indirect
	connectrpc.com/connect/v2 v2.2.0 // indirect
	github.com/antlr4-go/antlr/v4 v4.13.1 // indirect
	github.com/godbus/dbus/v5 v5.2.4 // indirect
	golang.org/x/exp v0.0.0-20261217223541-e6460879a3b2 // indirect
	golang.org/x/text v0.45.0 // indirect
	google.golang.org/genproto/googleapis/api v0.0.0-20261214173527-5f09e1c32006 // indirect
	google.golang.org/genproto/googleapis/rpc v0.0.0-20261214173527-5f09e1c32006 // indirect
)

tool github.com/m-this/tf2-mvm-bots-go/cmd/gen
