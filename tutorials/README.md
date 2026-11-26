# Tutorials

*Created: 2026-11-26*

## Abstract — read this first

**What this document is.** The index of HTAS's worked tutorials, and the
template every tutorial follows.

**Why it exists.** HydrologicalTwin is a systemic framework for the study of
socio-hydrological systems, and HTAS is its first implementation: the
scientific backend of CaWaQS-ViZ. The root [README.md](../README.md) says
what HTAS is for, and the [API capabilities](../docs/api_capabilities.md)
list what it can do. A tutorial instead walks one use case from start to
end, on data you can fetch.

**What you will find.** The rules a tutorial follows, and the list of
tutorials. The list is empty for now: the tutorials run on a public test
case that is not yet available, and none is written before it.

**Who it is for.** Anyone new to HTAS.

**What you need to do with it.** Read the rules, then work the tutorials in
the order of the list once it has entries.

```mermaid
graph LR
    README["README.md<br/>use cases"] --> IDX["tutorials/README.md<br/>YOU ARE HERE"]
    IDX --> TPL["_template.md"]
    IDX -.->|"to come"| T1["01 — first twin"]
    T1 --> REF["docs/<br/>the reference"]

    classDef here fill:#1565C0,color:#fff,stroke:#111,stroke-width:2px;
    class IDX here;
```

---

## What every tutorial holds

- Its file name is two digits, an underscore and a short name, and it is listed below.
- It opens with an abstract and a graph, as [_template.md](_template.md)
  shows, then a *Getting started* section: the commands alone, about twenty
  lines, to run it once without reading the rest.
- It names only what `src/` has: the tests that hold the other documents to
  `src/` hold the tutorials too.
- It runs on the public CaWaQS test case, fetched as
  [tests/README.md](../tests/README.md) describes, and does not repeat that
  recipe.
- A Python block is compiled by `pixi run test`, and run on the test case
  when `CWAQS_FIXTURE_ROOT` is set.

## The tutorials

None yet.
