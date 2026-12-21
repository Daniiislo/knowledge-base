# Vue SFC compiler integration plan

See the [specification](../specs/2026-12-21-vue-compiler-integration.md) and [Vietnamese plan](2026-12-21-vue-compiler-integration.vi.md).

1. Keep the legacy output as an oracle for supported facts. Add a versioned explicit compiler batch adapter and exercise the build CLI with original byte locations and scope rejection.
2. Stage the approved dependency closure per Vue major. Share the JS/TS Node and TypeScript payload, select a staged Vue major explicitly in the init runner, and verify missing requirements fail before writing.
3. Test both Vue majors with valid, dynamic, malformed and out-of-scope fixtures. Re-run pinned public scopes; grade verified targets as correct, wrong or unresolved and check previously supported edges directly. Confirm deterministic output.
4. Review safety and regressions independently. Retire the legacy parsing implementation only if the new pipeline clears the stated gates. Report unverified host invocation, unsupported versions, and remaining coverage separately. Do not commit or publish as part of this plan.
