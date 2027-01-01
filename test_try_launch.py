"""Offline regression tests: no network, OCI credentials, or cloud changes."""
import contextlib
import io
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

N = types.SimpleNamespace
class ServiceError(Exception):
    def __init__(self, status, code, message=""):
        self.status, self.code, self.message = status, code, message

def response(*items):
    return N(data=list(items))

fake = N(core=N(models=N(
    LaunchInstanceDetails=lambda **kw: N(**kw),
    InstanceSourceViaImageDetails=lambda **kw: N(**kw),
    CreateVnicDetails=lambda **kw: N(**kw),
    LaunchInstanceShapeConfigDetails=lambda **kw: N(**kw))),
    identity=N(), exceptions=N(ServiceError=ServiceError),
    retry=N(NoneRetryStrategy=lambda: None),
    pagination=N(list_call_get_all_results=lambda fn, **kw: fn(**kw)))
with patch.dict(sys.modules, {"oci": fake}):
    import try_launch as app

class RetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.instances, self.calls, self.volumes = [], [], []
        self.fail = None
        self.region = "ap-osaka-1"
        fake.core.ComputeClient = lambda cfg: N(
            list_instances=lambda **kw: response(*self.instances),
            list_images=lambda **kw: response(N(id="image", display_name="Ubuntu Minimal aarch64")),
            launch_instance=self.launch)
        fake.core.VirtualNetworkClient = lambda cfg: N(list_subnets=lambda **kw: response(
            N(id="subnet", display_name="discord-duplicate-link-subnet",
              prohibit_public_ip_on_vnic=False, lifecycle_state="AVAILABLE")))
        fake.core.BlockstorageClient = lambda cfg: N(
            list_volumes=lambda **kw: response(*self.volumes),
            list_boot_volumes=lambda **kw: response())
        fake.identity.IdentityClient = lambda cfg: N(
            list_region_subscriptions=lambda **kw: response(N(region_name=self.region, is_home_region=True)),
            list_availability_domains=lambda **kw: response(N(name="ad")))
    def launch(self, details, **kw):
        self.calls.append(details)
        if self.fail:
            raise self.fail
        return N(data=N(lifecycle_state="PROVISIONING"))
    def attempt(self, number):
        env = dict(OCI_USER_OCID="dummy", OCI_TENANCY_OCID="dummy",
                   OCI_FINGERPRINT="dummy", OCI_PRIVATE_KEY="dummy",
                   OCI_REGION="ap-osaka-1", ORACLE_ATTEMPT=str(number))
        with patch.dict(os.environ, env), patch.object(app, "CACHE_PATH", os.path.join(self.tmp.name, "cache")), contextlib.redirect_stdout(io.StringIO()) as out:
            rc = app.main()
        return rc, out.getvalue()
    def test_rotation_and_default_disk(self):
        for k in (1, 2, 3):
            self.attempt(k)
        self.assertEqual(len(self.calls), 3)
        self.assertEqual([c.shape for c in self.calls], ["VM.Standard.A1.Flex", "VM.Standard.A1.Flex", "VM.Standard.E2.1.Micro"])
        self.assertEqual([c.shape_config.ocpus for c in self.calls[:2]], [2, 1])
        self.assertFalse(hasattr(self.calls[0].source_details, "boot_volume_size_in_gbs"))
    def test_429_no_second_launch(self):
        self.fail = ServiceError(429, "TooManyRequests")
        rc, out = self.attempt(1)
        self.assertEqual((rc, out.splitlines()[-1], len(self.calls)), (0, "RATE_LIMITED", 1))
    def test_invalid_parameter_no_second_launch_or_secret(self):
        self.fail = ServiceError(400, "InvalidParameter", "boot volume ocid1.secret")
        rc, out = self.attempt(1)
        self.assertEqual((rc, out.splitlines()[-1], len(self.calls)), (2, "CONFIG_ERROR", 1))
        self.assertIn("boot volume", out)
        self.assertNotIn("ocid1.secret", out)
    def test_existing_half_only_launches_half(self):
        self.instances.append(N(shape="VM.Standard.A1.Flex", lifecycle_state="RUNNING",
                                display_name="muse-auto-approve", shape_config=N(ocpus=1, memory_in_gbs=6)))
        self.attempt(1)
        self.assertEqual(self.calls[0].shape_config.ocpus, 1)
        self.assertEqual(self.calls[0].display_name, "muse-auto-approve-2")
    def test_root_storage_guard(self):
        self.volumes.append(N(size_in_gbs=151, lifecycle_state="AVAILABLE"))
        rc, out = self.attempt(1)
        self.assertEqual((rc, out.splitlines()[-1], len(self.calls)), (2, "CONFIG_ERROR", 0))
    def test_wrong_home_region(self):
        self.region = "other"
        rc, out = self.attempt(1)
        self.assertEqual((rc, out.splitlines()[-1], len(self.calls)), (2, "CONFIG_ERROR", 0))
    def test_complete(self):
        self.instances = [
            N(shape="VM.Standard.A1.Flex", lifecycle_state="RUNNING", display_name="a", shape_config=N(ocpus=2, memory_in_gbs=12)),
            *[N(shape="VM.Standard.E2.1.Micro", lifecycle_state="RUNNING", display_name=str(k)) for k in (1, 2)]]
        rc, out = self.attempt(1)
        self.assertEqual((rc, out.splitlines()[-1], len(self.calls)), (0, "COMPLETE", 0))

if __name__ == "__main__":
    unittest.main()
