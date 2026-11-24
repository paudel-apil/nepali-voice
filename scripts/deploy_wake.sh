#!/usr/bin/env bash
# Creates (or updates) the wake page: an AWS Lambda with a public Function URL that starts the
# stopped EC2 VM and forwards to the call page once it is ready (wake/lambda_function.py).
# Meant for AWS CloudShell (already logged in, has the aws CLI and zip): upload this file and
# wake/lambda_function.py, then
#   bash deploy_wake.sh <instance-id> <site-url>
#   e.g. bash deploy_wake.sh i-0993394f8a0bbaf62 https://15-135-172-44.sslip.io
# It asks for web.access_code (stored only as a SHA-256 hash). Run it in the VM's region.
# Safe to re-run: it updates the code and settings and prints the URL again.
set -euo pipefail

INSTANCE_ID="${1:-}"
SITE_URL="${2:-}"
[ -n "$INSTANCE_ID" ] && [ -n "$SITE_URL" ] \
  || { echo "usage: $0 <instance-id> <https://site>" >&2; exit 2; }
[[ "$SITE_URL" == https://* ]] || { echo "site-url must start with https://" >&2; exit 2; }

FUNCTION=nepali-voice-wake
ROLE=nepali-voice-wake-role
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC=""
for candidate in "$HERE/lambda_function.py" "$HERE/../wake/lambda_function.py" ./lambda_function.py; do
  [ -f "$candidate" ] && { SRC="$candidate"; break; }
done
[ -n "$SRC" ] || { echo "lambda_function.py not found next to this script" >&2; exit 1; }

REGION="${AWS_REGION:-$(aws configure get region || true)}"
[ -n "$REGION" ] || { echo "no region: export AWS_REGION=ap-south-1" >&2; exit 1; }
export AWS_REGION="$REGION" AWS_PAGER=""
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
log() { printf '\n==> %s\n' "$*"; }

log "Checking instance $INSTANCE_ID in $REGION"
aws ec2 describe-instances --instance-ids "$INSTANCE_ID" \
  --query 'Reservations[0].Instances[0].State.Name' --output text
behaviour=$(aws ec2 describe-instance-attribute --instance-id "$INSTANCE_ID" \
  --attribute instanceInitiatedShutdownBehavior \
  --query 'InstanceInitiatedShutdownBehavior.Value' --output text)
# idle_stop.sh powers the VM off; with "terminate" that would delete it.
[ "$behaviour" = stop ] \
  || { echo "shutdown behaviour is '$behaviour', must be 'stop'" >&2; exit 1; }

read -r -s -p "web.access_code: " CODE; echo
[ -n "$CODE" ] || { echo "empty access code" >&2; exit 1; }
CODE_SHA=$(printf '%s' "$CODE" | sha256sum | cut -d' ' -f1)
unset CODE

log "IAM role $ROLE (start/describe this one instance, write logs)"
if ! aws iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROLE" --assume-role-policy-document '{
    "Version": "2012-10-17",
    "Statement": [{"Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"},
                   "Action": "sts:AssumeRole"}]}' >/dev/null
  aws iam attach-role-policy --role-name "$ROLE" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
  NEW_ROLE=1
fi
aws iam put-role-policy --role-name "$ROLE" --policy-name ec2-start --policy-document "{
  \"Version\": \"2012-10-17\",
  \"Statement\": [
    {\"Effect\": \"Allow\", \"Action\": \"ec2:StartInstances\",
     \"Resource\": \"arn:aws:ec2:$REGION:$ACCOUNT:instance/$INSTANCE_ID\"},
    {\"Effect\": \"Allow\", \"Action\": \"ec2:DescribeInstances\", \"Resource\": \"*\"}]}"
ROLE_ARN="arn:aws:iam::$ACCOUNT:role/$ROLE"
# A brand-new role takes a few seconds before Lambda may assume it.
[ -z "${NEW_ROLE:-}" ] || sleep 15

ZIP="$(mktemp -d)/wake.zip"
(cd "$(dirname "$SRC")" && zip -q "$ZIP" "$(basename "$SRC")")
ENV="Variables={INSTANCE_ID=$INSTANCE_ID,SITE_URL=$SITE_URL,ACCESS_CODE_SHA256=$CODE_SHA}"

log "Lambda function $FUNCTION"
if aws lambda get-function --function-name "$FUNCTION" >/dev/null 2>&1; then
  aws lambda update-function-code --function-name "$FUNCTION" --zip-file "fileb://$ZIP" >/dev/null
  aws lambda wait function-updated --function-name "$FUNCTION"
  aws lambda update-function-configuration --function-name "$FUNCTION" \
    --environment "$ENV" --role "$ROLE_ARN" >/dev/null
else
  aws lambda create-function --function-name "$FUNCTION" --runtime python3.12 \
    --handler lambda_function.lambda_handler --role "$ROLE_ARN" --zip-file "fileb://$ZIP" \
    --timeout 15 --memory-size 128 --environment "$ENV" >/dev/null
fi
aws lambda wait function-updated --function-name "$FUNCTION"

log "Public Function URL"
if ! aws lambda get-function-url-config --function-name "$FUNCTION" >/dev/null 2>&1; then
  aws lambda create-function-url-config --function-name "$FUNCTION" --auth-type NONE >/dev/null
fi
# A public URL needs both permissions (lambda:InvokeFunction only via the URL, since 2025).
aws lambda add-permission --function-name "$FUNCTION" --statement-id public-url \
  --action lambda:InvokeFunctionUrl --principal '*' --function-url-auth-type NONE \
  >/dev/null 2>&1 || true
aws lambda add-permission --function-name "$FUNCTION" --statement-id public-url-invoke \
  --action lambda:InvokeFunction --principal '*' --invoked-via-function-url \
  >/dev/null 2>&1 || true
URL=$(aws lambda get-function-url-config --function-name "$FUNCTION" \
  --query FunctionUrl --output text)

log "Checking ${URL}status"
ok=0
for _ in 1 2 3 4 5 6; do
  if curl -fsS --max-time 10 "${URL}status"; then echo; ok=1; break; fi
  sleep 5
done
[ "$ok" = 1 ] || { echo "the URL does not answer yet (403 = missing permission): re-run" >&2; exit 1; }

cat <<EOF

Wake page: $URL
Bookmark it and open it instead of $SITE_URL: it starts the server and forwards you.
EOF
