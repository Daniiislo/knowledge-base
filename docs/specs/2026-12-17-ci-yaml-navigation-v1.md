# CI YAML navigation v1
Read only repository-root .gitlab-ci.yml and direct .github/workflows/*.yml or *.yaml. Graph direct literal jobs, local needs, and scoped GitHub single-token shell script entry paths. Never evaluate workflows, Includes or commands, nor retain secret/config values.
Use bounded original UTF-8, preserve BOM/CRLF byte positions, give no graph facts for ambiguous structural mappings. Permit block scalars as opaque, classify executable references as static evidence only. Cross-workflow/external dependencies and partial syntax are unresolved.
References: https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax and https://docs.gitlab.com/ci/yaml/needs/.
