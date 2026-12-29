def node_ready(node, _fresh) -> bool:
    return bool(
        node.status == "active"
        and _fresh(node)
        and node.smtp_ready
        and node.imap_ready
        and node.tls_ready
        and node.backup_ready
    )


def overall_status(active_nodes, ready_nodes, runtime, failed_ops):
    overall = "healthy"
    if active_nodes and len(ready_nodes) != len(active_nodes):
        overall = "attention"
    if runtime.get("status") == "degraded" or failed_ops:
        overall = "attention"
    if active_nodes and not ready_nodes:
        overall = "critical"

    return overall
