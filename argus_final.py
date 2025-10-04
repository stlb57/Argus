import boto3
from botocore.exceptions import ClientError
import datetime
from pprint import pprint

# --- Configuration ---
REGIONS_TO_SCAN = ['us-east-1', 'ap-south-1']
IDLE_CPU_THRESHOLD = 2.0
IDLE_PERIOD_DAYS = 7

def find_unattached_ebs_volumes(ec2_client, region):
    """Scans for and returns a list of unattached EBS volumes."""
    print(f"  -> Scanning for unattached EBS volumes in {region}...")
    unattached_volumes = []
    try:
        paginator = ec2_client.get_paginator('describe_volumes')
        for page in paginator.paginate(Filters=[{'Name': 'status', 'Values': ['available']}]):
            for vol in page['Volumes']:
                unattached_volumes.append({
                    'Type': 'UnattachedVolume',
                    'VolumeId': vol['VolumeId'],
                    'Size': vol['Size'],
                    'CreateTime': vol['CreateTime'].isoformat(),
                    'Region': region
                })
    except ClientError as e:
        print(f"    ERROR: Could not scan EBS volumes in {region}. {e}")
    return unattached_volumes

def find_overly_permissive_security_groups(ec2_client, region):
    """Scans for and returns a list of security groups with port 22 open to the world."""
    print(f"  -> Scanning for insecure security groups in {region}...")
    insecure_groups = []
    try:
        response = ec2_client.describe_security_groups(
            Filters=[
                {'Name': 'ip-permission.cidr', 'Values': ['0.0.0.0/0']},
                {'Name': 'ip-permission.from-port', 'Values': ['22']},
                {'Name': 'ip-permission.to-port', 'Values': ['22']},
                {'Name': 'ip-permission.protocol', 'Values': ['tcp']}
            ]
        )
        for sg in response['SecurityGroups']:
            insecure_groups.append({
                'Type': 'InsecureSecurityGroup',
                'GroupId': sg['GroupId'],
                'GroupName': sg['GroupName'],
                'Description': sg.get('Description', ''),
                'Region': region
            })
    except ClientError as e:
        print(f"    ERROR: Could not scan security groups in {region}. {e}")
    return insecure_groups

def find_idle_ec2_instances(ec2_client, cloudwatch_client, region):
    """Scans for and returns a list of idle EC2 instances."""
    print(f"  -> Scanning for idle EC2 instances in {region}...")
    idle_instances = []
    try:
        paginator = ec2_client.get_paginator('describe_instances')
        running_instances = paginator.paginate(Filters=[{'Name': 'instance-state-name', 'Values': ['running']}])
        
        for page in running_instances:
            for reservation in page['Reservations']:
                for instance in reservation['Instances']:
                    inst_id = instance['InstanceId']
                    end = datetime.datetime.utcnow()
                    start = end - datetime.timedelta(days=IDLE_PERIOD_DAYS)

                    metrics = cloudwatch_client.get_metric_statistics(
                        Namespace='AWS/EC2',
                        MetricName='CPUUtilization',
                        Dimensions=[{'Name': 'InstanceId', 'Value': inst_id}],
                        StartTime=start,
                        EndTime=end,
                        Period=86400 * IDLE_PERIOD_DAYS,
                        Statistics=['Average']
                    )

                    if metrics['Datapoints']:
                        avg_cpu = metrics['Datapoints'][0]['Average']
                        if avg_cpu < IDLE_CPU_THRESHOLD:
                            idle_instances.append({
                                'Type': 'IdleEC2',
                                'InstanceId': inst_id,
                                'InstanceType': instance['InstanceType'],
                                'LaunchTime': instance['LaunchTime'].isoformat(),
                                'AverageCPU': round(avg_cpu, 2),
                                'Region': region
                            })
    except ClientError as e:
        print(f"    ERROR: Could not scan EC2 instances in {region}. {e}")
    return idle_instances

def find_public_s3_buckets(s3_client):
    """Scans for and returns a list of publicly accessible S3 buckets."""
    print("\nScanning for public S3 buckets (Global)...")
    public_buckets = []
    try:
        response = s3_client.list_buckets()
        for bucket in response['Buckets']:
            bucket_name = bucket['Name']
            try:
                # The modern, most reliable way to check for public access.
                pab_response = s3_client.get_public_access_block(Bucket=bucket_name)
                # If any of these are False, it's potentially public.
                if not all([
                    pab_response['PublicAccessBlockConfiguration']['BlockPublicAcls'],
                    pab_response['PublicAccessBlockConfiguration']['IgnorePublicAcls'],
                    pab_response['PublicAccessBlockConfiguration']['BlockPublicPolicy'],
                    pab_response['PublicAccessBlockConfiguration']['RestrictPublicBuckets']
                ]):
                    public_buckets.append({
                        'Type': 'PublicS3Bucket',
                        'BucketName': bucket_name,
                        'Region': s3_client.get_bucket_location(Bucket=bucket_name).get('LocationConstraint', 'us-east-1') or 'us-east-1'
                    })
            except ClientError as e:
                # This error means no Public Access Block is configured, which is a security risk in itself.
                if e.response['Error']['Code'] == 'NoSuchPublicAccessBlockConfiguration':
                    public_buckets.append({
                        'Type': 'PublicS3Bucket',
                        'BucketName': bucket_name,
                        'Reason': 'No Public Access Block configured.',
                        'Region': s3_client.get_bucket_location(Bucket=bucket_name).get('LocationConstraint', 'us-east-1') or 'us-east-1'
                    })
                else:
                    print(f"    - Could not check bucket {bucket_name}: {e}")
    except ClientError as e:
        print(f"  ERROR: Could not list S3 buckets. {e}")
    return public_buckets

def main():
    """Main orchestrator for the Argus scanner."""
    print("🚀 Starting Project Argus Scan...")
    final_report = {
        'scan_time': datetime.datetime.utcnow().isoformat(),
        'red_tier': [],
        'yellow_tier': []
    }

    # --- Global Scanners (Run Once) ---
    s3_client = boto3.client('s3')
    public_s3 = find_public_s3_buckets(s3_client)
    if public_s3:
        final_report['red_tier'].extend(public_s3)

    # --- Regional Scanners ---
    for region in REGIONS_TO_SCAN:
        print(f"\nScanning region: {region}...")
        try:
            ec2_client = boto3.client('ec2', region_name=region)
            cloudwatch_client = boto3.client('cloudwatch', region_name=region)

            # Red Tier
            final_report['red_tier'].extend(find_unattached_ebs_volumes(ec2_client, region))
            final_report['red_tier'].extend(find_overly_permissive_security_groups(ec2_client, region))

            # Yellow Tier
            final_report['yellow_tier'].extend(find_idle_ec2_instances(ec2_client, cloudwatch_client, region))
            
        except ClientError as e:
            print(f"  ERROR: Could not connect to region {region}. Skipping. Error: {e}")

    print("\n✅ Scan Complete!")
    print("\n--- Final Report ---")
    pprint(final_report)


if __name__ == '__main__':
    main()

