# Contributing

Outside code contributions are not accepted, as the README says under License. Bug reports by issue are welcome.

## Reporting a bug

Use the bug report template. It asks for:

- the exact command you ran and its output
- what you expected
- your operating system and the versions of Python, Node and .NET

Do not include real data, tenant ids, environment addresses, user names or keys. For anything private, follow [SECURITY.md](SECURITY.md).

## Checks the maintainer runs

```
make setup
make check
```

Every change goes through a pull request, and the `ci` workflow runs the same steps. No test or workflow signs in to Power Platform.
