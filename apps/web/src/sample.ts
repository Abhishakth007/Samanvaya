// Public captions from a local sample search with one offer and one linked certificate.
import type { Signal } from "./swarm";

export const sample: Signal[] = [
  ["run.created", "manager", "Search planned.", "", ""],
  ["task.started", "manager", "Coordinating checks for this request version.", "", ""],
  ["task.planned", "supplier", "Check supplier offers against the request.", "", ""],
  ["task.planned", "evidence", "Check linked evidence for matching offers.", "", ""],
  ["task.planned", "alternatives", "Compare eligible options without substitutions.", "", ""],
  ["task.started", "supplier", "Checking products, stock, base cost, freshness and lead time.", "", ""],
  ["tool.started", "supplier", "Searching the published catalogue.", "", "search_offers"],
  ["tool.completed", "supplier", "Found one published offer.", "", "search_offers"],
  ["task.reported", "supplier", "Sent one matching offer to Evidence.", "evidence", ""],
  ["task.reported", "supplier", "One offer passed the initial checks.", "manager", ""],
  ["task.completed", "supplier", "Report delivered to the manager.", "", ""],
  ["task.started", "evidence", "Checking supplier ownership, publication, coverage and dates.", "", ""],
  ["tool.started", "evidence", "Checking one linked record.", "", "read_evidence"],
  ["tool.completed", "evidence", "Read one published evidence record.", "", "read_evidence"],
  ["task.reported", "evidence", "Sent one eligible offer to Alternatives.", "alternatives", ""],
  ["task.reported", "evidence", "One offer passed evidence checks. Supplier records do not establish authenticity.", "manager", ""],
  ["task.completed", "evidence", "Report delivered to the manager.", "", ""],
  ["task.started", "alternatives", "Ranking by base cost, then shorter lead time.", "", ""],
  ["task.reported", "alternatives", "One eligible offer.", "manager", ""],
  ["task.completed", "alternatives", "Report delivered to the manager.", "", ""],
  ["task.completed", "manager", "One eligible offer. Confirm freight, taxes and delivery before committing.", "", ""],
  ["run.completed", "manager", "One eligible offer. Confirm freight, taxes and delivery before committing.", "", ""]
].map(([type, agent, summary, recipient_task_id, tool_name]) => ({
  type, agent, payload: { summary, recipient_task_id, tool_name },
})) as Signal[];
