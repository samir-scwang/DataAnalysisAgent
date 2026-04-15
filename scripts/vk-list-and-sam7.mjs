import { withMcpSession, parseToolText, getInitialProjectId } from "./vk-mcp-client.mjs";

function normalizeIssues(parsed) {
  if (Array.isArray(parsed)) return parsed;
  if (parsed.issues) return parsed.issues;
  if (parsed.data?.issues) return parsed.data.issues;
  return [];
}

await withMcpSession(async (session) => {
  const { project_id, project_name } = await getInitialProjectId(session);
  const listRes = await session.callTool("list_issues", { project_id, limit: 200 });
  const listPayload = parseToolText(listRes);
  const issues = normalizeIssues(listPayload);

  const sam7 = issues.find((i) => (i.simple_id || "").toUpperCase() === "SAM-7");
  let detail = null;
  if (sam7?.id) {
    const g = await session.callTool("get_issue", { issue_id: sam7.id });
    detail = parseToolText(g);
  }

  const reposRes = await session.callTool("list_repos", {});
  const reposPayload = parseToolText(reposRes);
  const repos = Array.isArray(reposPayload) ? reposPayload : reposPayload.repos || reposPayload.repositories || [];

  console.log(
    JSON.stringify(
      {
        project_id,
        project_name,
        issue_count: issues.length,
        issues_preview: issues.map((i) => ({
          id: i.id,
          simple_id: i.simple_id,
          title: i.title,
          status: i.status,
          parent_issue_id: i.parent_issue_id,
        })),
        sam7_summary: sam7,
        sam7_detail: detail,
        repos_preview: repos.map((r) => ({ id: r.id, name: r.name })),
      },
      null,
      2
    )
  );
});
