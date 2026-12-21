# Security policy

## Supported versions

Pracomat is an early version. Only the latest release receives fixes.

## Reporting a vulnerability

Please do not open a public issue. Report it privately through GitHub: open the **Security** tab of this repository and click **Report a vulnerability**. Describe what an attacker can do, how to reproduce it and which version you used.

You will get a first answer within 7 days. When the fix is released, you will be credited in the release notes unless you prefer otherwise.

## What matters most here

Pracomat handles personal data: your CV, your contact details, your job search and the tokens of the AI model you use. By default the panel listens only on `127.0.0.1`, and every page address contains a random token from your settings. Reports about any way to reach the panel, its token or your data from outside your computer are the most valuable.
