#!/usr/bin/env node
import * as cdk from 'aws-cdk-lib';
import { AgentCoreStack } from '../lib/agentcore-stack';

const app = new cdk.App();

const envName = app.node.tryGetContext('env') ?? 'prod';
const modelId = app.node.tryGetContext('modelId') ?? 'eu.amazon.nova-2-lite-v1:0';

new AgentCoreStack(app, `kai-AgentCoreStack-${envName}`, {
  env: {
    account: process.env.CDK_DEFAULT_ACCOUNT,
    region: process.env.CDK_DEFAULT_REGION ?? 'eu-west-1',
  },
  envName,
  modelId,
  description: `kai chat agent on Bedrock AgentCore Runtime (${envName})`,
});

cdk.Tags.of(app).add('Project', 'kai');
cdk.Tags.of(app).add('Environment', envName);
