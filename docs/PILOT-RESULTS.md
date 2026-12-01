# A buyer and a reviewer tried two quotes

We exercised the .18 Linux ARM64 release with fictional quotes, separate accounts and a real Qwen2.5 1.5B model running on the CPU. Browser automation operated both accounts and supplied the reviewer’s corrections. Timings reflect this machine and scripted interaction. Time spent reading an actual quote or discussing a purchase will vary.

## Two pilot accounts, one comparison

The buyer supplied two offers for ten keyboard trays, with a delivered budget of EUR 150. Alder quoted EUR 10 per tray and EUR 10 freight for the order. Birch quoted EUR 14 per tray with freight included. Neither quote gave a lead time.

| Step | Observed on Linux ARM64 |
| --- | --- |
| Unpack, verify checksums, start a fresh Compose project and get the sign-in files | 56 s total, including 55 s in the launcher. Docker images and the 986 MB GGUF were already cached. |
| Submit the text and wait for the model’s first reviewable draft | 24.7 s |
| Buyer and reviewer go from a running Workspace to an accepted revision | 30 s, including inference, using a scripted correction |
| Stop the trial and start it again with the same bundle | 21.7 s to reopen. The saved reviewer decision and the SHA-256 of the accepted document matched. |

The model identified Alder as cheaper. The reviewer asked for both delivered totals and the outstanding lead times. The independent worksheet gave **EUR 110** for Alder and **EUR 140** for Birch. The buyer submitted a revision showing the EUR 30 difference and asking for the dates. The assigned reviewer accepted that version. The link to the original draft still opened it for reading.

## Employee sign-in and a second purchase

We installed a fresh organization with Keycloak and signed in as an owner, a buyer and a separate reviewer. The owner published the comparison agent and selected the local 1,024-token response profile. The buyer submitted two fictional supplier files.

The draft repeated Larch Tools three times, left its calculations incomplete and called Kestrel's freight cheaper even though the quote said freight would be priced separately. Workspace displayed the lines in each submitted file beside the model's claims.

![Supplier names, the model's incomplete calculations and exact matches highlighted in the submitted text](images/supplier-review-sources.png)

The reviewer used the quoted figures to establish **24 × EUR 8 + EUR 12 = EUR 204 delivered** for Larch. Kestrel's price was **24 × USD 7 = USD 168 before freight**. The quotes gave delivery times of 10 and 9 days, both inside the 12-day limit. The buyer still needed a freight quote and a USD/EUR rate to rank the delivered prices.

![Reviewer worksheet showing 24 units at EUR 8 plus EUR 12 freight, for a delivered total of EUR 204](images/supplier-review-worksheet.png)

The reviewer returned the draft. The buyer submitted a corrected version and the assigned reviewer accepted it. We followed the old link and saw the original draft in read-only mode. We downloaded the accepted document and the separate approval record and verified that their SHA-256 digests matched.

| Measured interval | Time |
| --- | --- |
| Start the fresh organization with the prepared identity configuration and cached dependencies until SSO was ready | 56.7 s |
| Submit the first task until its draft was saved | 20.8 s |
| Submit the first task until the scripted reviewer accepted the correction, including model time | 36.4 s |
| Start a second purchase on the same published agent until the new draft was saved | 11.0 s |

Starting the second task left the first purchase and its accepted document intact. On the second pair of offers the model gave 108 for a delivered price that should have been 88. Reusing the agent saved the setup step. The buyer still needed to check the arithmetic.

## Download and cold start on Linux AMD64

A fresh GitHub-hosted Ubuntu 24.04 x86-64 runner downloaded the public .18 archive and its checksum, unpacked it, and ran the same launcher without supplying cached weights. It reached Workspace readiness and signed in as three distinct accounts (owner, buyer and reviewer) in **41 seconds** from the start of the download. Of that, 40 seconds were spent starting the pilot and checking the three credentials. The model weights were downloaded during startup. This check covers the public package and sign-in on AMD64. The document comparisons above ran on ARM64. [GitHub Actions run](https://github.com/ArtAndrew/RunVerge/actions/runs/46737139599)

[Run the same two-person trial](SUPPLIER-PILOT.md). The [sample inputs and answer key](../examples/supplier-offers/README.md) also include a case where delivery costs and a conversion rate are missing.
