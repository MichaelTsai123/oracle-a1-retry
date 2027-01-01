#!/usr/bin/env python3
"""Try once to launch the Oracle Always Free instances in Osaka.

Credentials come only from environment variables (GitHub Actions Secrets).
Prints exactly one result word on the last line:
  COMPLETE / NO_CAPACITY / RATE_LIMITED / CONFIG_ERROR / ERROR
Launch events are printed as MICRO_LAUNCHED <name> / A1_LAUNCHED <size>
lines before the result word. Never prints OCIDs, account identifiers,
or key material. Lookup results (availability domain, subnet, images)
are cached in a local file for the duration of one workflow run so each
attempt checks existing instances/storage and submits at most one launch call;
the cache file holds OCIDs and must never be printed or committed.
"""
import json
import os
import sys

import oci

SSH_PUBLIC_KEY = (
    "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIO02HzvrnSPyZ/EpVl4CCRYLT2s8F6XtGZ6sNAFl44hW "
    "muse-auto-approve-oracle"
)
A1_NAMES = ("muse-auto-approve", "muse-auto-approve-2")
MICRO_NAMES = ("micro-1", "micro-2")
CACHE_PATH = os.environ.get("ORACLE_LOOKUP_CACHE", ".oracle-lookup-cache.json")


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


def classify_service_error(exc) -> str:
    """Map an Oracle ServiceError to auth / rate_limited / capacity / error."""
    status = getattr(exc, "status", None)
    code = str(getattr(exc, "code", "") or "")
    message = str(getattr(exc, "message", "") or "").lower()
    if status in (401, 403):
        return "auth"
    if status == 429:
        return "rate_limited"
    if status in (400, 404, 409):
        return "configuration"
    if "capacity" in message or (status == 500 and code == "InternalError"):
        return "capacity"
    return "error"


def print_safe_diagnostic(exc):
    # Public logs: only known categories, never raw OCI messages.
    message = str(getattr(exc, "message", "") or "").lower()
    hints = ("boot volume", "bootvolume", "subnet", "image", "shape",
             "availability domain", "ocpu", "memory", "limit", "quota",
             "public ip", "ssh")
    matches = [hint for hint in hints if hint in message]
    print("configuration error categories: " + (", ".join(matches) or "unknown; check OCI console"))


def a1_total_ocpus(instances) -> float:
    total = 0.0
    for inst in instances:
        if inst.shape != "VM.Standard.A1.Flex":
            continue
        shape_config = getattr(inst, "shape_config", None)
        ocpus = getattr(shape_config, "ocpus", None)
        total += float(ocpus) if ocpus else 0.0
    return total


def a1_attempts(total_ocpus: float):
    """Sizes to try given the A1 OCPUs already owned (free cap is 2)."""
    if total_ocpus == 0:
        return [(2, 12), (1, 6)]
    if total_ocpus == 1:
        # Half-size machine already grabbed: only the second half fits.
        return [(1, 6)]
    # Already at/over the cap, or an unexpected partial total where any
    # standard size would exceed the free allowance: launch nothing.
    return []


def missing_names(instances, shape, candidate_names):
    """Names to launch so the shape reaches len(candidate_names) machines."""
    existing = [i for i in instances if i.shape == shape]
    missing_count = len(candidate_names) - len(existing)
    if missing_count <= 0:
        return []
    used = {i.display_name for i in instances}
    free_names = [n for n in candidate_names if n not in used]
    return free_names[:missing_count]


def load_cache() -> dict:
    try:
        with open(CACHE_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cache(cache: dict) -> None:
    try:
        # The cache holds OCIDs; keep it owner-only even though the
        # runner is ephemeral.
        fd = os.open(CACHE_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(cache, fh)
    except OSError:
        pass  # cache is an optimization; a failed write just re-queries


def lookup(cache, key, fetch):
    if not cache.get(key):
        value = fetch()
        if value:
            # Never cache a miss (None/empty): the next attempt must
            # re-query instead of failing on the cached miss all run.
            cache[key] = value
            save_cache(cache)
        return value
    return cache[key]


def launch(compute, tenancy, availability_domain, subnet_id, name, shape,
           image_id, shape_config=None):
    extra = {"shape_config": shape_config} if shape_config is not None else {}
    details = oci.core.models.LaunchInstanceDetails(
        compartment_id=tenancy,
        availability_domain=availability_domain,
        display_name=name,
        shape=shape,
        **extra,
        source_details=oci.core.models.InstanceSourceViaImageDetails(
            source_type="image",
            image_id=image_id,
        ),
        create_vnic_details=oci.core.models.CreateVnicDetails(
            subnet_id=subnet_id, assign_public_ip=True
        ),
        metadata={"ssh_authorized_keys": SSH_PUBLIC_KEY},
    )
    return compute.launch_instance(details, retry_strategy=oci.retry.NoneRetryStrategy()).data


def main() -> int:
    config = build_config()
    tenancy = config["tenancy"]
    compute = oci.core.ComputeClient(config)
    network = oci.core.VirtualNetworkClient(config)
    identity = oci.identity.IdentityClient(config)
    cache = load_cache()
    home_region = lookup(cache, "home_region", lambda: next(
        (r.region_name for r in identity.list_region_subscriptions(tenancy_id=tenancy).data
         if r.is_home_region), None))
    if home_region != config["region"]:
        print("configuration error: selected region is not tenancy home region")
        print("CONFIG_ERROR")
        return 2

    instances = [
        i
        for i in oci.pagination.list_call_get_all_results(compute.list_instances, compartment_id=tenancy).data
        if i.lifecycle_state not in ("TERMINATED", "TERMINATING")
    ]

    total_ocpus = a1_total_ocpus(instances)
    micro_count = sum(1 for i in instances if i.shape == "VM.Standard.E2.1.Micro")
    if total_ocpus >= 2 and micro_count >= len(MICRO_NAMES):
        print(f"complete: A1 total {total_ocpus:g} OCPU, "
              f"{micro_count} micro machines")
        print("COMPLETE")
        return 0

    def fetch_availability_domain():
        return identity.list_availability_domains(
            compartment_id=tenancy
        ).data[0].name

    def fetch_subnet_id():
        subnets = oci.pagination.list_call_get_all_results(network.list_subnets, compartment_id=tenancy).data
        subnets = [s for s in subnets if not s.prohibit_public_ip_on_vnic and s.lifecycle_state == "AVAILABLE"]
        subnet = next(
            (s for s in subnets if s.display_name == "discord-duplicate-link-subnet"),
            None,
        ) or next((s for s in subnets if not s.prohibit_public_ip_on_vnic), None)
        return subnet.id if subnet else None

    def fetch_image_id(shape, require_aarch64):
        images = compute.list_images(
            compartment_id=tenancy,
            operating_system="Canonical Ubuntu",
            operating_system_version="24.04",
            shape=shape,
            sort_by="TIMECREATED",
            sort_order="DESC",
        ).data
        if require_aarch64:
            images = [i for i in images if "aarch64" in i.display_name]
        image = next((i for i in images if "Minimal" in i.display_name), None) or (
            images[0] if images else None
        )
        return image.id if image else None

    availability_domain = lookup(cache, "availability_domain",
                                 fetch_availability_domain)
    subnet_id = lookup(cache, "subnet_id", fetch_subnet_id)
    if not subnet_id:
        print("no public subnet found")
        print("ERROR")
        return 1

    # At most one launch per attempt. Favor A1, but rotate Micro fairly.
    attempt = max(1, int(os.environ.get("ORACLE_ATTEMPT", "1")))
    micros_to_launch = missing_names(instances, "VM.Standard.E2.1.Micro", MICRO_NAMES)
    attempts = a1_attempts(total_ocpus)
    total_memory = sum(float(i.shape_config.memory_in_gbs or 0)
                       for i in instances if i.shape == "VM.Standard.A1.Flex"
                       and getattr(i, "shape_config", None))
    attempts = [(cpu, mem) for cpu, mem in attempts if total_memory + mem <= 12]
    if total_ocpus < 2 and not attempts:
        print("configuration error: current A1 allocations cannot fit the requested target")
        print("CONFIG_ERROR")
        return 2
    if attempts and micros_to_launch:
        slot = (attempt - 1) % 3
        if slot == 2:
            attempts = []
        else:
            micros_to_launch = []
            attempts = [attempts[min(slot, len(attempts) - 1)]]
    elif attempts:
        attempts = [attempts[(attempt - 1) % len(attempts)]]
    micros_to_launch = micros_to_launch[:1]
    if not attempts and not micros_to_launch:
        print("configuration error: no safe launch candidate")
        print("CONFIG_ERROR")
        return 2

    # Account for existing root-compartment boot and data volumes before
    # creating another default 50 GB boot volume. Never delete or resize.
    storage = oci.core.BlockstorageClient(config)
    volumes = oci.pagination.list_call_get_all_results(
        storage.list_volumes, compartment_id=tenancy).data
    boot_volumes = oci.pagination.list_call_get_all_results(
        storage.list_boot_volumes, availability_domain=availability_domain,
        compartment_id=tenancy).data
    used_gb = sum(int(v.size_in_gbs) for v in [*volumes, *boot_volumes]
                  if v.lifecycle_state not in ("TERMINATED",))
    if used_gb + 50 > 200:
        print(f"configuration error: root storage budget would exceed 200 GB (used {used_gb} GB)")
        print("CONFIG_ERROR")
        return 2

    rate_limited = False
    hard_error = False

    print(f"current allocation: A1 {total_ocpus:g} OCPU/{total_memory:g} GB, {micro_count} Micro, root storage {used_gb} GB")

    # The two free E2.1.Micro instances (separate allowance).
    if micros_to_launch:
        micro_image_id = lookup(
            cache, "micro_image_id",
            lambda: fetch_image_id("VM.Standard.E2.1.Micro", False))
        if not micro_image_id:
            print("no Ubuntu 24.04 x86 image found")
            print("ERROR")
            return 1
        for name in micros_to_launch:
            try:
                launch(compute, tenancy, availability_domain, subnet_id,
                       name, "VM.Standard.E2.1.Micro", micro_image_id)
            except oci.exceptions.ServiceError as exc:
                kind = classify_service_error(exc)
                print(f"micro {name} failed: {exc.status} {exc.code}")
                if kind == "auth":
                    print(f"auth error: {exc.status} {exc.code}")
                    print("ERROR")
                    return 1
                if kind == "rate_limited":
                    rate_limited = True
                    break
                if kind == "configuration":
                    print_safe_diagnostic(exc)
                    print("CONFIG_ERROR")
                    return 2
                if kind == "error":
                    hard_error = True
                continue
            print(f"MICRO_LAUNCHED {name}")
            micro_count += 1

    # A1 allocation: alternate full and half sizes across attempts.
    if attempts and not rate_limited:
        a1_image_id = lookup(
            cache, "a1_image_id",
            lambda: fetch_image_id("VM.Standard.A1.Flex", True))
        if not a1_image_id:
            print("no Ubuntu 24.04 aarch64 image found")
            print("ERROR")
            return 1
        used_names = {i.display_name for i in instances}
        a1_name = next((n for n in A1_NAMES if n not in used_names),
                       A1_NAMES[-1])
        for ocpus, memory_gb in attempts:
            try:
                inst = launch(
                    compute, tenancy, availability_domain, subnet_id,
                    a1_name, "VM.Standard.A1.Flex", a1_image_id,
                    shape_config=oci.core.models.LaunchInstanceShapeConfigDetails(
                        ocpus=ocpus, memory_in_gbs=memory_gb
                    ),
                )
            except oci.exceptions.ServiceError as exc:
                kind = classify_service_error(exc)
                print(f"launch {ocpus} OCPU/{memory_gb}GB failed: "
                      f"{exc.status} {exc.code}")
                if kind == "auth":
                    print(f"auth error: {exc.status} {exc.code}")
                    print("ERROR")
                    return 1
                if kind == "rate_limited":
                    rate_limited = True
                    break
                if kind == "configuration":
                    print_safe_diagnostic(exc)
                    print("CONFIG_ERROR")
                    return 2
                if kind == "error":
                    hard_error = True
                continue
            print(f"A1_LAUNCHED {ocpus} OCPU/{memory_gb}GB "
                  f"state={inst.lifecycle_state}")
            total_ocpus += ocpus
            break

    if total_ocpus >= 2 and micro_count >= len(MICRO_NAMES):
        print(f"complete: A1 total {total_ocpus:g} OCPU, "
              f"{micro_count} micro machines")
        print("COMPLETE")
        return 0
    if hard_error:
        print("ERROR")
        return 1
    if rate_limited:
        print("RATE_LIMITED")
        return 0
    print(f"waiting: A1 total {total_ocpus:g} OCPU, "
          f"{micro_count} micro machines")
    print("NO_CAPACITY")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except oci.exceptions.ServiceError as exc:
        kind = classify_service_error(exc)
        if kind == "auth":
            print(f"auth error: {exc.status} {exc.code}")
            print("ERROR")
            sys.exit(1)
        if kind == "rate_limited":
            print(f"rate limited: {exc.status} {exc.code}")
            print("RATE_LIMITED")
            sys.exit(0)
        if kind == "configuration":
            print_safe_diagnostic(exc)
            print("CONFIG_ERROR")
            sys.exit(2)
        print(f"service error: {exc.status} {exc.code}")
        print("ERROR")
        sys.exit(1)
    except Exception as exc:  # noqa: BLE001 - never leak a traceback as success
        # Any other failure (network, empty lists, SDK surprises) is an
        # ERROR the workflow backs off on, not a silent NO_CAPACITY.
        print(f"unexpected error: {type(exc).__name__}")
        print("ERROR")
        sys.exit(1)
