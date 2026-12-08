output "record_ids" {
  description = "Cloudflare record IDs, keyed by the label used in var.records."
  value       = { for k, r in cloudflare_dns_record.this : k => r.id }
}
