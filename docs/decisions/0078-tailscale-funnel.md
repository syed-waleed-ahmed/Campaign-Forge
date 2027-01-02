# ADR-078: One computer online with Tailscale Funnel

- **Status:** accepted
- **Date:** 2026-12-31

## Context

A team needs a server that everybody can reach. That meant a server, a domain and a proxy with a
certificate. The free hosts that could run the program ask for a card, pause it, or delete its disk
([free-tier policy](../FREE_TIER_POLICY.md)). Tailscale Funnel gives a program on a computer a public
HTTPS address in its free plan. A test on 2026-12-31 found two gaps: Funnel cannot add the header
`Strict-Transport-Security`, and the limits counted a whole IPv6 address, although a client can choose
half of it freely.

## Decision

- Funnel is a documented way to run a team from one computer ([deployment](../DEPLOYMENT.md)). Nothing in
  the program knows it or depends on it.
- A limit by client address counts an IPv6 address by its /64 network, and an IPv4 address that is
  written as IPv6 as the IPv4 address.
- `CF_API_HSTS_SECONDS` lets the server send `Strict-Transport-Security` on answers over HTTPS. It is 0
  by default, because the header binds every program under the same host name.
- Postgres is not built. It was planned for a host without a disk, and it comes back if a team outgrows
  one computer.

## Consequences

- The address answers only while the computer is on. A request took 0.5 to 1.1 seconds in the test.
- Funnel is in beta, and its free plan is for non-commercial use.
- The name of the device is in a public certificate log for good.
- People in one IPv6 network share a limit, as people behind one IPv4 address do. Somebody with a larger
  network still has many /64 networks. The limit of attempts for one account does not depend on the
  address ([ADR-073](0073-team-workspace-and-roles.md)).
