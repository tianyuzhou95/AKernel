# Copyright (c) 2026 Ant Group Corporation.
# SPDX-License-Identifier: Apache-2.0

"""Controller reconnection must not create or accidentally delete a sandbox."""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from akernel_sdk import Sandbox
from akernel_sdk._addresses import Endpoint
from akernel_sdk._backends import adx
from akernel_sdk._backends.base import BackendConfig
from akernel_sdk._backends.errors import BackendOperationError


class SandboxAttachTests(unittest.TestCase):
    def setUp(self):
        self.backend = adx.AdxBackend(
            BackendConfig(
                api_endpoint=Endpoint("api.example", 443, "https", True),
                gateway_endpoint=Endpoint("data.example", 80, "http", False),
                token="test-token",
            )
        )
        self.native = MagicMock()
        self.native.id = "default-existing"
        self.native.get_info.return_value = SimpleNamespace(
            id=self.native.id,
            state="running",
            image="example-image",
            cpu=1000,
            memory=2048,
        )
        self.native.commands.list.return_value = []
        self.addCleanup(patch.stopall)
        patch("akernel_sdk.sandbox.load_backend", return_value=self.backend).start()
        self.attach = patch.object(
            adx._OwnedSandbox, "from_id", return_value=self.native
        ).start()
        self.create = patch.object(self.backend, "create").start()
        self.delete = patch.object(adx.adx_environment.Environment, "delete").start()

    def test_default_attachment_only_closes_local_clients(self):
        with Sandbox.from_id(self.native.id) as sandbox:
            self.assertEqual(sandbox.id, self.native.id)
            self.assertEqual(sandbox.get_info().image, "example-image")
            self.assertIsNone(sandbox.reverse_tunnel)
            self.assertIsNone(sandbox.startup_command)
            with self.assertRaises(ValueError):
                sandbox.get_port_url(8080)
        self.create.assert_not_called()
        self.delete.assert_not_called()
        self.native.close.assert_called_once()
        self.native.commands.list.assert_called_once()
        self.attach.assert_called_once_with(
            self.native.id, connection=self.backend._connection
        )

    def test_owned_attachment_explicitly_deletes_on_cleanup(self):
        sandbox = Sandbox.from_id(self.native.id, owned=True)
        sandbox.kill()
        sandbox.kill()
        self.create.assert_not_called()
        self.delete.assert_called_once_with(
            self.native.id, connection=self.backend._connection
        )

    def test_missing_environment_never_falls_back_to_create(self):
        self.attach.side_effect = RuntimeError("not found")
        with self.assertRaises(BackendOperationError):
            Sandbox.from_id("default-missing", owned=True)
        self.create.assert_not_called()
        self.delete.assert_not_called()

    def test_failed_owned_attachment_does_not_delete_existing_environment(self):
        self.native.get_info.side_effect = RuntimeError("unavailable")
        with self.assertRaises(BackendOperationError):
            Sandbox.from_id(self.native.id, owned=True)
        self.native.close.assert_called_once()
        self.delete.assert_not_called()

    def test_failed_route_probe_only_closes_attachment(self):
        self.native.commands.list.side_effect = RuntimeError("route unavailable")
        with self.assertRaises(BackendOperationError):
            Sandbox.from_id(self.native.id, owned=True)
        self.native.close.assert_called_once()
        self.delete.assert_not_called()

    def test_invalid_inputs_do_not_contact_backend(self):
        for value in (None, "", " ", 123):
            with self.assertRaises(ValueError):
                Sandbox.from_id(value)
        with self.assertRaises(TypeError):
            Sandbox.from_id(self.native.id, owned=1)
        self.attach.assert_not_called()
