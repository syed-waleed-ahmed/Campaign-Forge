# Security policy

## Supported versions

| Version | Security fixes |
| --- | --- |
| 3.1.x | Yes |
| Older versions | No. Upgrade to 3.1.x |

## Reporting a vulnerability

**Please don't report a vulnerability in a public issue.** Use GitHub's private reporting instead: open
the **Security** tab of this repository and choose **Report a vulnerability**. If that option is missing,
open an issue titled "Security contact request" without any details, and the maintainer will reply with a
private channel.

A good report says

- what is affected, with the version or commit;
- how to reproduce it;
- what an attacker could do with it.

Never include a real API key, not even an expired one.

You can expect an acknowledgement within 7 days, and an assessment with a plan or a fix as soon as the
problem is understood. Fixes are released as a patch version and noted in the [changelog](CHANGELOG.md).
The report is credited if you agree.

## Scope

**In scope:**

- the `campaign_forge` package, the command line, the HTTP API and the campaign app in this repository;
- the public preview at https://syed-waleed-ahmed.github.io/Campaign-Forge/.

**Out of scope:**

- vulnerabilities in model providers, in GitHub Pages or in third-party packages. Please report those to
  their maintainers. CI audits the packages on every pull request and once a week.
- prompt injection that only changes the wording of generated texts. No defence makes a model immune, and
  the design limits what a successful injection can do.
- denial of service against the public preview. It is static files without a server of this project.

## How Campaign Forge is protected

- The [security model](docs/SECURITY.md) lists the threats, the control for each, and what remains.
- [Deployment](docs/DEPLOYMENT.md) explains how to protect your own server and its secrets.
