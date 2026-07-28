import * as path from 'path';
import * as cdk from 'aws-cdk-lib';
import * as bedrockagentcore from 'aws-cdk-lib/aws-bedrockagentcore';
import * as ecrAssets from 'aws-cdk-lib/aws-ecr-assets';
import * as iam from 'aws-cdk-lib/aws-iam';
import { Construct } from 'constructs';

export interface AgentCoreStackProps extends cdk.StackProps {
  /** Environment suffix; part of every kai resource name. */
  readonly envName: string;
  /** Bedrock inference profile the agent generates with. */
  readonly modelId: string;
}

/**
 * Everything the chat agent needs: the container image, the AgentCore runtime
 * that hosts it, its endpoint, and the execution role granting read access to
 * the knowledge base and the intelligence table.
 *
 * `cdk deploy` builds and publishes the image as part of this stack — there is
 * no separate docker build, ECR repository or push step to run by hand.
 */
export class AgentCoreStack extends cdk.Stack {
  public readonly runtimeArn: string;

  constructor(scope: Construct, id: string, props: AgentCoreStackProps) {
    super(scope, id, props);

    const { envName, modelId } = props;
    const region = cdk.Stack.of(this).region;
    const account = cdk.Stack.of(this).account;

    const image = new ecrAssets.DockerImageAsset(this, 'KaiAgentImage', {
      // The build context is the repository root: the Dockerfile installs the
      // uv workspace member packages/kai_core from source.
      directory: path.join(__dirname, '../../../..'),
      file: 'apps/agent/Dockerfile',
      // AgentCore Runtime only accepts arm64 images; without this the image
      // would inherit the build machine's architecture.
      platform: ecrAssets.Platform.LINUX_ARM64,
    });

    const vectorBucketArn = `arn:aws:s3vectors:${region}:${account}:bucket/kai-${envName}-vectors`;
    const tableArn = `arn:aws:dynamodb:${region}:${account}:table/kai-${envName}-intelligence`;

    const executionRole = new iam.Role(this, 'RuntimeExecutionRole', {
      roleName: `kai-${envName}-agentcore-execution`,
      description: 'Execution role for the kai AgentCore runtime',
      assumedBy: new iam.ServicePrincipal('bedrock-agentcore.amazonaws.com', {
        // Confused-deputy guard: only this account's AgentCore resources may
        // assume the role.
        conditions: {
          StringEquals: { 'aws:SourceAccount': account },
          ArnLike: { 'aws:SourceArn': `arn:aws:bedrock-agentcore:${region}:${account}:*` },
        },
      }),
      inlinePolicies: {
        RuntimeAccessPolicy: new iam.PolicyDocument({
          statements: [
            new iam.PolicyStatement({
              sid: 'ECRImageAccess',
              actions: ['ecr:BatchGetImage', 'ecr:GetDownloadUrlForLayer'],
              resources: [`arn:aws:ecr:${region}:${account}:repository/*`],
            }),
            new iam.PolicyStatement({
              sid: 'ECRTokenAccess',
              actions: ['ecr:GetAuthorizationToken'],
              resources: ['*'],
            }),
            new iam.PolicyStatement({
              sid: 'RuntimeLogGroups',
              actions: ['logs:CreateLogGroup', 'logs:DescribeLogStreams'],
              resources: [`arn:aws:logs:${region}:${account}:log-group:/aws/bedrock-agentcore/runtimes/*`],
            }),
            new iam.PolicyStatement({
              sid: 'DescribeLogGroups',
              actions: ['logs:DescribeLogGroups'],
              resources: [`arn:aws:logs:${region}:${account}:log-group:*`],
            }),
            new iam.PolicyStatement({
              sid: 'RuntimeLogStreams',
              actions: ['logs:CreateLogStream', 'logs:PutLogEvents'],
              resources: [
                `arn:aws:logs:${region}:${account}:log-group:/aws/bedrock-agentcore/runtimes/*:log-stream:*`,
              ],
            }),
            new iam.PolicyStatement({
              sid: 'Tracing',
              actions: [
                'xray:PutTraceSegments',
                'xray:PutTelemetryRecords',
                'xray:GetSamplingRules',
                'xray:GetSamplingTargets',
              ],
              resources: ['*'],
            }),
            new iam.PolicyStatement({
              sid: 'Metrics',
              actions: ['cloudwatch:PutMetricData'],
              resources: ['*'],
              conditions: { StringEquals: { 'cloudwatch:namespace': 'bedrock-agentcore' } },
            }),
            new iam.PolicyStatement({
              sid: 'GetAgentAccessToken',
              actions: [
                'bedrock-agentcore:GetWorkloadAccessToken',
                'bedrock-agentcore:GetWorkloadAccessTokenForJWT',
                'bedrock-agentcore:GetWorkloadAccessTokenForUserId',
              ],
              resources: [
                `arn:aws:bedrock-agentcore:${region}:${account}:workload-identity-directory/default`,
                `arn:aws:bedrock-agentcore:${region}:${account}:workload-identity-directory/default/workload-identity/kai_agent_${envName}-*`,
              ],
            }),
            new iam.PolicyStatement({
              sid: 'BedrockInference',
              actions: ['bedrock:InvokeModel', 'bedrock:InvokeModelWithResponseStream'],
              resources: [
                // A cross-region inference profile dispatches to several EU
                // regions, so the foundation-model ARNs stay wildcarded.
                'arn:aws:bedrock:*::foundation-model/amazon.nova-2-lite-v1:0',
                'arn:aws:bedrock:*::foundation-model/amazon.titan-embed-text-v2:0',
                `arn:aws:bedrock:${region}:${account}:inference-profile/${modelId}`,
              ],
            }),
            new iam.PolicyStatement({
              sid: 'KnowledgeBaseRead',
              actions: [
                's3vectors:QueryVectors',
                's3vectors:GetVectors',
                's3vectors:GetIndex',
                's3vectors:ListIndexes',
              ],
              resources: [vectorBucketArn, `${vectorBucketArn}/index/*`],
            }),
            new iam.PolicyStatement({
              sid: 'IntelligenceTableRead',
              // The agent only reads; ingest writes are the Lambda's job.
              actions: ['dynamodb:Query', 'dynamodb:GetItem'],
              resources: [tableArn],
            }),
          ],
        }),
      },
    });

    const runtime = new bedrockagentcore.CfnRuntime(this, 'AgentRuntime', {
      // The name pattern forbids dashes.
      agentRuntimeName: `kai_agent_${envName}`,
      description: 'kai product-intelligence chat agent',
      agentRuntimeArtifact: { containerConfiguration: { containerUri: image.imageUri } },
      roleArn: executionRole.roleArn,
      protocolConfiguration: 'HTTP',
      networkConfiguration: { networkMode: 'PUBLIC' },
      environmentVariables: {
        AWS_REGION: region,
        KAI_ENV: envName,
        MODEL_ID: modelId,
        // The AgentCore HTTP contract fixes the container port at 8080.
        PORT: '8080',
        PYTHONUNBUFFERED: '1',
      },
    });

    new bedrockagentcore.CfnRuntimeEndpoint(this, 'AgentRuntimeEndpoint', {
      name: 'LIVE',
      agentRuntimeId: runtime.attrAgentRuntimeId,
      // Tracking the version means each deploy repoints the endpoint at the
      // runtime version this stack just published.
      agentRuntimeVersion: runtime.attrAgentRuntimeVersion,
    });

    this.runtimeArn = runtime.attrAgentRuntimeArn;

    new cdk.CfnOutput(this, 'AgentRuntimeArn', {
      value: this.runtimeArn,
      description: 'Set as AGENT_RUNTIME_ARN on the frontend',
      exportName: `${envName}-KaiAgentRuntimeArn`,
    });
  }
}
