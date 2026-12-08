variable "zone_id" {
  description = "ID of the Cloudflare zone (domain) that will hold the records."
  type        = string
}

variable "records" {
  description = "DNS records to manage, keyed by a short label."
  type = map(object({
    name    = string
    type    = string
    content = string
    proxied = optional(bool, false)
    ttl     = optional(number, 1) # 1 means automatic
    comment = optional(string, "Managed by Terraform (demo)")
  }))

  validation {
    condition     = alltrue([for r in values(var.records) : contains(["A", "AAAA", "CNAME", "TXT"], r.type)])
    error_message = "Only A, AAAA, CNAME and TXT records are supported in this demo."
  }

  validation {
    condition     = alltrue([for r in values(var.records) : !r.proxied || contains(["A", "AAAA", "CNAME"], r.type)])
    error_message = "Only A, AAAA and CNAME records can be proxied."
  }
}
