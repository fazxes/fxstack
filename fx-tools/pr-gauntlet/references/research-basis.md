# Research Basis

This is a maintenance ledger, not normal run context. Established sources have
higher authority than 2026 preprints; preprints are labeled as such.

| Source | Retained lesson | Skill artifact | Verification case |
|---|---|---|---|
| [Google review guidance](https://google.github.io/eng-practices/review/reviewer/looking-for.html) | Review design, whole-file context, edge cases, complexity, and test validity; stop early on fundamental design failure | Risk router and early-stop rule | Contextual ownership |
| [NIST SSDF](https://csrc.nist.gov/pubs/sp/800/218/final) | Integrate security and address root causes | Conditional security routing | Permission bypass |
| [Microsoft STRIDE](https://learn.microsoft.com/en-us/azure/security/develop/threat-modeling-tool-threats) | Turn trust-boundary changes into pointed abuse questions | Security attack cases | External mutation denial |
| [OWASP WSTG](https://owasp.org/www-project-web-security-testing-guide/stable/) | Combine architecture, source, workflow misuse, error handling, and dynamic testing | Balanced boundary attacks | Gateway and protocol cases |
| [LLVM libFuzzer](https://llvm.org/docs/LibFuzzer.html) | Bound hostile input, preserve seeds, minimize reproducers | Attack and artifact schema | Missing reproducer |
| [Principles of chaos engineering](https://principlesofchaos.org/) | Define steady state, realistic event, blast radius, and cleanup | Ordered-failure schema | Recovery after failure |
| [Mutation testing study](https://arxiv.org/abs/2103.07189) | Plausible artificial faults expose weak tests | Per-decision bounded mutation policy | Surviving guard removal |
| [c-CRAB](https://arxiv.org/abs/2603.23448), 2026 preprint | Fluent review is not enough; executable evidence is stronger | Finding gate | Prose versus proof |
| [SWE-PRBench](https://arxiv.org/abs/2603.26130), 2026 preprint | Broad context can dilute review attention | Focused immutable packets | Contextual ownership |
| [SWE-Cycle](https://arxiv.org/abs/2605.13139), 2026 preprint | Static-only success can mismeasure assembled behavior | Real-binary requirement | Mock/binary divergence |
| [ABTest](https://arxiv.org/abs/2604.03362), 2026 preprint | Reusable interaction patterns and artifacts expose anomalies; flags require validation | Attack catalog and verification | Incident-shaped cases |
| [Over-mocking](https://arxiv.org/abs/2602.00409), 2026 empirical preprint | Agent tests overuse mocks and may miss integration | Mock budget | Real TTY path |
| [Metamorphic testing](https://arxiv.org/abs/2605.28321), 2026 preprint | Relations provide executable oracles without exact outputs | Metamorphic attack class | Equivalent paths |
| [TDAD](https://arxiv.org/abs/2603.08806), 2026 preprint | Hidden tests and semantic mutation reduce specification gaming | Pressure evals and mutation probes | Unseen weakened safeguard |

Repository-specific authority remains `fx/AGENTS.md`, current source, current
tests, and current runtime evidence.
