# Security

Report a problem by opening an issue without private details. If the report has private details, contact Mehmet Tuzunkan through https://www.linkedin.com/in/mstuzunkan and share the details there.

The repo holds no credentials and no real data. No test or workflow connects to a Power Platform environment, and none holds a Power Platform credential. The CLI is run only with commands that need no sign-in profile (see docs/local-limits.md).

The package has one direct runtime dependency, `jsonschema`, used to check the flow file. The schema check gets an empty registry, so it does not fetch references, and `tests/test_flow_schema.py` runs the shipped flow and its broken copies with socket connections blocked. `make flow` refuses literal addresses, ids and email addresses in the flow file, in the forms listed in docs/spec.md; the schema address is the one exception. The rule reads only the flow JSON file, not the `.data.xml` file or the environment variable definition files.

The API in `src/ledgerpower/api/` is for a run on one machine: it listens on 127.0.0.1, has one shared key and no TLS. The key text in the README is a placeholder, and the app refuses to start with it.

The loopback server holds at most 16 connections at a time and closes any further one without an answer. It drops a connection that is silent for 10 seconds, and cuts off any connection after 15 seconds in total. A slow client can still hold all the places for that long, and can do so again by connecting again. The server does not use a request body. After its answer it reads and drops up to 1000000 bytes that the client still sends, so a body of that size gets the answer; a client that sends a larger body may see the connection reset before it reads the answer. The access log leaves out the query string.
