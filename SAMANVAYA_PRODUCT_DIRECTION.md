# Samanvaya — Product Direction

## Canonical decisions

These decisions supersede the earlier Milega documents wherever they conflict.

1. **The product name is Samanvaya.** “Milega” is the previous working name.
2. **Supplier-provided information is the authoritative source.** Suppliers will feed their own information into Samanvaya. Agents work from that information rather than treating general web browsing as the system of record.
3. **Web browsing is optional, not foundational.** It may be added later for discovery or supplementary research, but recommendations must be grounded in supplier-provided data and must identify its freshness and uncertainty.
4. **Samanvaya is domain-agnostic.** Textiles and food are examples, not boundaries. Any business domain should be able to use the product with suitable configuration, fields, workflows and terminology.

## What this means

Samanvaya is a conversational coordination layer between businesses and their suppliers. A business states what it needs; agents interpret the request, search and compare the supplier information available to that tenant, identify gaps or conflicts, and present an explainable recommendation.

The product should not pretend to have universal live supplier knowledge. Its trust model begins with: who supplied the information, when it was supplied, what it covers, and whether the buyer has permission to use it.

## Product boundary for the next phase

The next design task is to define how suppliers provide and maintain their information, how businesses consume it, how tenant boundaries are enforced, and how the agent workflow adapts to different domains. Architecture, integrations and implementation choices should follow those decisions.

## Document status

`Problem_Overview.txt`, `Samanvaya_Internal_Concept.docx` and `Samanvaya_Hackathon_Proposal.docx` are the current editable project sources. The PDFs in this folder are prior submission snapshots; they remain unchanged as historical records and should not be treated as the current product definition.
