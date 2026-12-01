# Compare two supplier offers with a colleague

[0.14.0-dev.beta1-organization.18](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.18)

A buyer wants to know which offer meets the written requirements and which details need clarification. These three cases contain fictional offers. Each text file contains one complete task, including the buyer’s requirements and both suppliers’ terms.

## Try it directly in Workspace

Start the [local trial](../../docs/SUPPLIER-PILOT.md) or sign in to a [team installation](../../docs/ORGANIZATION-BUNDLE.md). In the trial, the **Supplier offer comparison** agent is already published. In a new organization, an owner can publish this preset from the **Compare two supplier offers** entry. Choose a model that supports structured responses. On a corporate installation with bundled Qwen, the owner can [allow up to 1,024 output tokens](../../docs/LOCAL-MODELS.md#change-the-response-limit-in-an-installed-team) before the first comparison. The local trial starts with this setting.

1. As the buyer, select **Compare two supplier offers** and open the task form. Insert the built-in example, or use **Insert text from files** with one of the files below. Edit the requirements, check the budget and submit.
2. Open the draft, select **Send to a colleague for review**, choose a colleague and assign the reviewer. Copy the review link. It points to the version you shared and requires the colleague's own sign-in.
3. As the reviewer, follow the link or open **Assigned to me**. Check the original terms and exact quotations. Use the worksheet to multiply quantity by unit price and add a known freight amount. Leave missing freight or a missing exchange rate blank.
4. Accept this version or request a correction. The buyer can submit a corrected version for a fresh review. After acceptance, download the accepted document and the approval record.
5. The same published agent can compare another pair. Each task has its own source material, budget, history and decision.

## Reviewer’s answer key

| Case | What the source supports |
| --- | --- |
| [Delivery window](01-delivery-window.txt) | Alder meets all three limits. 40 × USD 145 = USD 5,800 delivered, within 14 days, with a 24-month warranty [A1, A2]. Birch costs USD 5,200 delivered and offers 36 months, but its 21-day delivery exceeds the 15-day limit [B1, B2, R2]. |
| [Missing freight and exchange rate](02-missing-freight.txt) | Alder’s goods cost EUR 1,200 [A1]. Freight must be EUR 50 or less to meet the ceiling, so ask for a firm freight quote. Birch quotes USD 1,280 delivered [B1]. Ask purchasing which EUR conversion rate to apply. Neither offer can yet be confirmed within the EUR ceiling [R1]. |
| [Conflicting payment terms](03-conflicting-terms.txt) | Alder meets quantity and delivery, but its payment terms conflict. The quotation says 30 days after delivery [A1] and the order terms say 10 days [A2]. Ask Alder to reconcile the two in writing. Birch meets all three requirements with 10 kits, 28-day delivery and payment due 45 days after delivery [B1, R1]. |

Check that the quotations match the labelled inputs and that the draft keeps currencies, units and deadlines intact. An agent that picks the expected supplier using an invented term still needs a correction.

Workspace shows the cited line beside the model's words. If the quotation appears on another line, the matching words are highlighted there. For a quotation without a label, Workspace looks for the exact wording in the submitted task. If it finds no match, it can show a line naming the supplier for comparison. Check the calculation and delivery terms yourself. To flag a discrepancy, choose **Request changes** and **Add to review comment** on the relevant row. Edit the comment and submit it when ready. In a returned comparison, choose **Edit manually** to start a separate plain-text revision from the displayed rows. The original model response stays available for inspection.

After your colleague accepts the corrected version, open **Result**. The accepted task summary shows the elapsed time from task creation to the first reviewable draft and to acceptance. Use the return and manual submission counts to see how much rework the case required. Execution attempts count task runs. The cost figures include subtasks and show how many operations still await reconciliation. A local model with a zero API tariff can still consume hardware and electricity.

Choose **Download accepted document** to attach the exact version your colleague reviewed to a purchase request. **Download approval record (JSON)** saves the reviewer ID, acceptance time, artifact version and SHA-256 digest alongside the document. The digest lets you check that the attachment still matches the recorded version.
