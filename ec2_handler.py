import boto3
import logging

LOG_FILE_NAME = 'ec2-output.log'

class EC2ResourceHandler:
    """EC2 Resource handler."""

    def __init__(self):
        self.client = boto3.client('ec2')

        logging.basicConfig(filename=LOG_FILE_NAME,
                            level=logging.DEBUG, filemode='w',
                            format='%(asctime)s %(message)s',
                            datefmt='%m/%d/%Y %I:%M:%S %p')
        self.logger = logging.getLogger("EC2ResourceHandler")


    def _get_ami_id(self):
        self.logger.info("Retrieving AMI id")
        images_response = self.client.describe_images(
            Owners=['amazon'],
            Filters=[
                {'Name': 'architecture',
                 'Values': ['x86_64']},
                {'Name': 'hypervisor',
                 'Values': ['xen']},
                {'Name': 'virtualization-type',
                 'Values': ['hvm']},
                {'Name': 'image-type',
                 'Values': ['machine']},
                {'Name': 'root-device-type',
                 'Values': ['ebs']},
                {'Name': 'name',
                 'Values': ['amzn2-ami-hvm-*-x86_64-gp2']},
                {'Name': 'state',
                 'Values': ['available']},
            ],
        )
        ami_id = ''
        images = images_response['Images']
        images_sorted = sorted(images, key=lambda x: x['CreationDate'], reverse=True)
        if images_sorted:
            ami_id = images_sorted[0]['ImageId']
            self.logger.info("Found AMI: %s (%s)", ami_id, images_sorted[0]['Name'])
            print("Using AMI: %s (%s)" % (ami_id, images_sorted[0]['Name']))
        return ami_id

    def _get_userdata(self):
        user_data = """#!/bin/bash
yum update -y
yum install -y httpd php
service httpd start
chkconfig httpd on
groupadd www
usermod -a -G www ec2-user
chown -R root:www /var/www
chmod 2775 /var/www
find /var/www -type d -exec chmod 2775 {} +
find /var/www -type f -exec chmod 0664 {} +
echo "<?php phpinfo(); ?>" > /var/www/html/phpinfo.php
"""
        return user_data

    def _get_security_groups(self):
        security_groups = []

        default_sg_response = self.client.describe_security_groups(
            Filters=[
                {'Name': 'group-name', 'Values': ['default']}
            ]
        )
        default_security_group_id = default_sg_response['SecurityGroups'][0]['GroupId']
        self.logger.info("Default security group id: %s", default_security_group_id)
        print("Default security group id: %s" % default_security_group_id)

        http_security_group_id = ''
        sg_name = 'http-access'
        try:
            sg_response = self.client.create_security_group(
                GroupName=sg_name,
                Description='Security group for HTTP access on port 80'
            )
            http_security_group_id = sg_response['GroupId']
            self.logger.info("Created HTTP security group: %s", http_security_group_id)
            print("Created HTTP security group: %s" % http_security_group_id)

            self.client.authorize_security_group_ingress(
                GroupId=http_security_group_id,
                IpPermissions=[
                    {
                        'IpProtocol': 'tcp',
                        'FromPort': 80,
                        'ToPort': 80,
                        'IpRanges': [{'CidrIp': '0.0.0.0/0'}]
                    }
                ]
            )
            self.logger.info("Authorized HTTP ingress on port 80 from 0.0.0.0/0")
            print("Authorized HTTP ingress on port 80 from 0.0.0.0/0")

        except self.client.exceptions.ClientError as e:
            if e.response['Error']['Code'] == 'InvalidGroup.Duplicate':
                existing = self.client.describe_security_groups(
                    Filters=[{'Name': 'group-name', 'Values': [sg_name]}]
                )
                http_security_group_id = existing['SecurityGroups'][0]['GroupId']
                self.logger.info("HTTP security group already exists: %s", http_security_group_id)
                print("HTTP security group already exists: %s" % http_security_group_id)
            else:
                raise

        security_groups.append(default_security_group_id)
        security_groups.append(http_security_group_id)
        return security_groups

    def create(self):
        ami_id = self._get_ami_id()

        if not ami_id:
            print("AMI ID missing..Exiting")
            exit()

        user_data = self._get_userdata()

        security_groups = self._get_security_groups()

        response = self.client.run_instances(
            ImageId=ami_id,
            InstanceType='t3.micro',
            MaxCount=1,
            MinCount=1,
            Monitoring={'Enabled': False},
            UserData=user_data,
            SecurityGroupIds=security_groups
        )

        instance_id = response['Instances'][0]['InstanceId']
        self.logger.info("Created instance with id: %s", instance_id)
        print("Created instance with id: %s" % instance_id)

        return instance_id


    def get(self, instance_id):
        self.logger.info("Entered get")

        print("Waiting for instance %s to be in 'running' state..." % instance_id)
        waiter = self.client.get_waiter('instance_running')
        waiter.wait(InstanceIds=[instance_id])

        response = self.client.describe_instances(
            InstanceIds=[instance_id]
        )

        instance = response['Reservations'][0]['Instances'][0]
        public_dns = instance.get('PublicDnsName', '')
        public_ip = instance.get('PublicIpAddress', '')

        self.logger.info("Public DNS: %s", public_dns)
        self.logger.info("Public IP: %s", public_ip)

        print("Public DNS Name: %s" % public_dns)
        print("Public IP Address: %s" % public_ip)
        print("")
        print("You can access the PHP info page at:")
        print("  http://%s/phpinfo.php" % public_dns)
        print("  http://%s/phpinfo.php" % public_ip)

        return


    def delete(self, instance_id):
        self.logger.info("Entered delete")

        response = self.client.terminate_instances(
            InstanceIds=[instance_id]
        )

        state = response['TerminatingInstances'][0]['CurrentState']['Name']
        self.logger.info("Instance %s state: %s", instance_id, state)
        print("Instance %s is now: %s" % (instance_id, state))

        return


def main():

    ec2_handler = EC2ResourceHandler()

    print("Spinning up EC2 instance")

    instance_id = ec2_handler.create()
    print("EC2 instance provisioning started")

    input("Hit Enter to continue>")
    ec2_handler.get(instance_id)

    input("Hit Enter to continue>")
    ec2_handler.delete(instance_id)


if __name__ == '__main__':
    main()
