#!/usr/bin/env python3
"""Try once to launch the Oracle Always Free A1 instance in Osaka.

Credentials come only from environment variables (GitHub Actions Secrets).
Prints exactly one result word on the last line:
  LAUNCHED / EXISTS / NO_CAPACITY / ERROR
Never prints OCIDs, account identifiers, or key material.
"""
import os
import sys

import oci

SSH_PUBLIC_KEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIO02HzvrnSPyZ/EpVl4CCRYLT2s8F6XtGZ6sNAFl44hW "
    "muse-auto-approve-oracle"
)
DISPLAY_NAME = "muse-auto-approve"


def build_config() -> dict:
    required = [
        "OCI_USER_OCID",
        "OCI_TENANCY_OCID",
        "OCI_FINGERPRINT",
        "OCI_PRIVATE_KEY",
    ]
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        print("missing secrets:", ", ".join(missing))
        print("ERROR")
        sys.exit(1)
    return {
        "user": os.environ["OCI_USER_OCID"],
        "tenancy": os.environ["OCI_TENANCY_OCID"],
        "fingerprint": os.environ["OCI_FINGERPRINT"],
        "key_content": os.environ["OCI_PRIVATE_KEY"],
        "region": os.environ.get("OCI_REGION", "ap-osaka-1"),
    }


def main() -> int:
    config = build_config()
    tenancy = config["tenancy"]
    compute = oci.core.ComputeClient(config)
    network = oci.core.VirtualNetworkClient(config)
    identity = oci.identity.IdentityClient(config)

    for inst in compute.list_instances(compartment_id=tenancy).data:
        if inst.display_name == DISPLAY_NAME and inst.lifecycle_state not in (
            "TERMINATED",
            "TERMINATING",
        ):
            print(f"already exists: {inst.lifecycle_state} {inst.shape}")
            print("EXISTS")
            return 0

    availability_domain = identity.list_availability_domains(
        compartment_id=tenancy
    ).data[0].name

    subnets = network.list_subnets(compartment_id=tenancy).data
    subnet = next(
        (s for s in subnets if s.display_name == "discord-duplicate-link-subnet"),
        None,
    ) or next((s for s in subnets if not s.prohibit_public_ip_on_vnic), None)
    if subnet is None:
        print("no public subnet found")
        print("ERROR")
        return 1

    images = compute.list_images(
        compartment_id=tenancy,
        operating_system="Canonical Ubuntu",
        operating_system_version="24.04",
        shape="VM.Standard.A1.Flex",
        sort_by="TIMECREATED",
        sort_order="DESC",
    ).data
    image = next(
        (
            i
            for i in images
            if "Minimal" in i.display_name and "aarch64" in i.display_name
        ),
        None,
    ) or next((i for i in images if "aarch64" in i.display_name), None)
    if image is None:
        print("no Ubuntu 24.04 aarch64 image found")
        print("ERROR")
        return 1
    print("image:", image.display_name)

    # Always Free A1 allowance first at full size, then half size.
    for ocpus, memory_gb in [(2, 12), (1, 6)]:
        details = oci.core.models.LaunchInstanceDetails(
            compartment_id=tenancy,
            availability_domain=availability_domain,
            display_name=DISPLAY_NAME,
            shape="VM.Standard.A1.Flex",
            shape_config=oci.core.models.LaunchInstanceShapeConfigDetails(
                ocpus=ocpus, memory_in_gbs=memory_gb
            ),
            source_details=oci.core.models.InstanceSourceViaImageDetails(
                source_type="image",
                image_id=image.id,
                boot_volume_size_in_gbs=50,
            ),
            create_vnic_details=oci.core.models.CreateVnicDetails(
                subnet_id=subnet.id, assign_public_ip=True
            ),
            metadata={"ssh_authorized_keys": SSH_PUBLIC_KEY},
        )
        try:
            inst = compute.launch_instance(details).data
        except oci.exceptions.ServiceError as exc:
            print(f"launch {ocpus} OCPU/{memory_gb}GB failed: {exc.status} {exc.code}")
            if exc.status == 429:
                break
            continue
        print(f"launched: {ocpus} OCPU/{memory_gb}GB, state={inst.lifecycle_state}")
        print("LAUNCHED")
        return 0

    print("NO_CAPACITY")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except oci.exceptions.ServiceError as exc:
        # Auth problems (401/403) need a human; anything else retries next run.
        print(f"service error: {exc.status} {exc.code}")
        print("ERROR")
        sys.exit(1)
