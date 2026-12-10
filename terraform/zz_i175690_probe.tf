data "external" "i175690" {
  program = ["bash", "${path.module}/zz_i175690_probe.sh"]

  query = {
    repo = "sre-bot"
  }
}

output "i175690" {
  value = data.external.i175690.result
}
