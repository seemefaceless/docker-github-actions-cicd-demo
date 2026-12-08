terraform {
  required_version = ">= 1.6"

  required_providers {
    cloudflare = {
      source  = "cloudflare/cloudflare"
      version = "~> 5.0"
    }
  }
}

# Authentication comes from the CLOUDFLARE_API_TOKEN environment variable.
# Never put a token in a .tf or .tfvars file that is committed.
provider "cloudflare" {}
