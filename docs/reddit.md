# King County launch

## Draft post

**I built a free, open-source calculator to compare King County marketplace plans using the care you expect**

I made [BenefitPredict](https://benefitpredict.org/wa/king/) because comparing premiums alone left me wondering what I’d actually pay.

Try an example household, then compare three plans side by side. Add a prescription, weekly therapy or a knee MRI and see how much the order changes. If you already have a plan, you can also look up a procedure and compare estimated costs at local clinics.

I’m the developer. This is an independent project. The calculator runs in your browser and remembering inputs is optional. You can [inspect the code, contribute or fork it](https://github.com/timothycrosley/benefitpredict).

There are real limits. The two plan years share clinic prices. Some prices come from other insurers when local data is thin. A provider in a rate file can still be out of network. Check with your insurer and [Washington Healthplanfinder](https://www.wahealthplanfinder.org/) before acting on an estimate.

I’d especially like to hear where a result feels confusing or where a plan document disagrees. Please use fictional examples or public sources. Don’t post your bill, medical details, screenshots of personal estimates or a comparison link.

## Release checklist

- [ ] Check the destination community’s current self-promotion and link rules. Ask moderators first where required.
- [ ] Review the latest monthly data report, insurer links with access warnings and changes in plan terms. Confirm any enrollment dates against Healthplanfinder on posting day.
- [ ] Run the model and browser checks in the README. Review the 2026 comparison, partial-year, pregnancy and restricted medicine flows with fictional examples.
- [ ] After release approval, confirm the production redirect, social preview, source links, mobile layout and data dates in a fresh browser. Compare the deployed build against the reviewed revision.
- [ ] Start with one local community. Monitor feedback and prioritize discrepancies that could change eligibility, plan order or a medication decision. Remove sensitive details from public issue reports promptly.
