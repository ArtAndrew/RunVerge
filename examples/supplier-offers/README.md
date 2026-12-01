# Compare two supplier offers with a colleague

[0.14.0-dev.beta1-organization.15](https://github.com/ArtAndrew/RunVerge/releases/tag/0.14.0-dev.beta1-organization.15). To try this with two colleagues, first install the [organization bundle](../../docs/ORGANIZATION-BUNDLE.md) and enroll their accounts.

A buyer wants to know which offer meets the written requirements and which details need clarification. These three cases contain fictional offers. Each text file contains one complete task, including the buyer’s requirements and both suppliers’ terms.

## Try it directly in Workspace

After publishing the **Supplier offer comparison** agent, open its task form and choose **Compare two supplier offers**. The buyer’s requirements and both fictional offers appear in the editable task description. Read the text and select **Create task** when ready. The **Missing freight and exchange rate** row below is the answer key for this example. A colleague using Workspace on another computer can run it without downloading a file.

## Run the delivery-window case

1. **The buyer creates the agent.** Open **Agents → Create agent** and choose **Supplier offer comparison**. The preset selects a structured comparison with one row per supplier. Read the instructions, choose a text model that supports JSON Schema responses, and set the budget. Clear the format checkbox if your provider only supports plain text. Save the draft and publish it. A fixture executor cannot assess an offer.
2. **The buyer shares the published version.** In **Agents**, select **Copy link for a colleague** on the published agent. Send that link to a colleague who can create tasks in the same RunVerge organization. Both people need access to the same Workspace address.
3. **The colleague starts the comparison.** Open the link and sign in with your own account. In the task form, choose **Insert text from files** and select [01-delivery-window.txt](01-delivery-window.txt) from your copy of these examples. Its contents appear in the description. Check the requirements, source labels, budget and attempt limit, then select **Create task**. Keep the answer key below for the review.
4. **The buyer checks the draft.** When the result is ready, the colleague opens **Send to a colleague for review**, finds the buyer and selects **Assign reviewer**. The buyer opens **Assigned to me**, opens **Original task and source material** in the decision dialog to check quotes and amounts against the submitted terms, and accepts the result or requests a specific correction.
5. For the next case, the colleague can open the same agent link again and select a different file. Each task keeps its own input, draft, budget and decision.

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
