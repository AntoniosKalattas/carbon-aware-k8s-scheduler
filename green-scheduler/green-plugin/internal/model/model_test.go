package model

import (
	"fmt"
	"math"
	"testing"
)

func config(mode string) Config {
	return Config{mode, 10.5, map[string]Profile{"cyprus": {40, 700}, "greece": {60, 350}, "italy": {80, 100}}}
}
func TestPolicyChangesWinner(t *testing.T) {
	e, c := config("energy"), config("carbon")
	if err := e.Validate(); err != nil {
		t.Fatal(err)
	}
	if e.Score("cyprus") != 100 || e.Score("italy") != 0 {
		t.Fatal("energy ordering")
	}
	if c.Score("italy") != 100 || c.Score("cyprus") != 0 {
		t.Fatal("carbon ordering")
	}
	if c.Score("missing") != 0 {
		t.Fatal("missing fallback")
	}
	if math.Abs(c.Cost(c.Regions["cyprus"])-0.0816666666667) > 1e-10 {
		t.Fatal("units")
	}
}
func TestEqualAndZeroCarbon(t *testing.T) {
	c := config("carbon")
	c.Regions = map[string]Profile{"a": {40, 0}, "b": {40, 0}}
	if err := c.Validate(); err != nil {
		t.Fatal(err)
	}
	if c.Score("a") != 100 || c.Score("b") != 100 {
		t.Fatal("equal costs")
	}
}

var sink int64

// BenchmarkScore measures one Score call (one node) under each mode.
func BenchmarkScore(b *testing.B) {
	for _, mode := range []string{"energy", "carbon"} {
		c := config(mode)
		b.Run(mode, func(b *testing.B) {
			for i := 0; i < b.N; i++ {
				sink += c.Score("greece")
			}
		})
	}
}

// BenchmarkScoreNodes scores N nodes per op (regions assigned round-robin),
// mirroring one Score phase over N feasible nodes for a single Pod.
func BenchmarkScoreNodes(b *testing.B) {
	regions := []string{"cyprus", "greece", "italy"}
	c := config("carbon")
	for _, n := range []int{3, 6, 100} {
		nodes := make([]string, n)
		for i := range nodes {
			nodes[i] = regions[i%len(regions)]
		}
		b.Run(fmt.Sprintf("nodes=%d", n), func(b *testing.B) {
			for i := 0; i < b.N; i++ {
				for _, r := range nodes {
					sink += c.Score(r)
				}
			}
		})
	}
}

func TestInvalidInputs(t *testing.T) {
	for _, v := range []float64{-1, 0, math.NaN(), math.Inf(1)} {
		c := config("energy")
		c.Seconds = v
		if c.Validate() == nil {
			t.Fatal("accepted invalid duration")
		}
	}
	c := config("carbon")
	c.Regions["x"] = Profile{40, -1}
	if c.Validate() == nil {
		t.Fatal("negative carbon")
	}
	c = config("bogus")
	if c.Validate() == nil {
		t.Fatal("invalid mode")
	}
}
