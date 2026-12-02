module matrixone-local/openagent-trial

go 1.25.0

require (
	github.com/go-sql-driver/mysql v1.6.0
	github.com/the-open-agent/openagent v0.0.0
	modernc.org/sqlite v1.18.1
	xorm.io/xorm v1.2.5
)

require (
	github.com/golang/snappy v0.0.5-0.20220116011046-fa5810519dcb // indirect
	github.com/google/uuid v1.6.0 // indirect
	github.com/mattn/go-isatty v0.0.20 // indirect
	github.com/remyoudompheng/bigfft v0.0.0-20200410134404-eec4a21b6bb0 // indirect
	github.com/syndtr/goleveldb v1.0.1-0.20210819022825-2ae1ddf74ef7 // indirect
	golang.org/x/sys v0.46.0 // indirect
	modernc.org/libc v1.17.1 // indirect
	modernc.org/mathutil v1.5.0 // indirect
	modernc.org/memory v1.2.1 // indirect
	xorm.io/builder v0.3.9 // indirect
)

replace github.com/the-open-agent/openagent => ../sources/openagent
