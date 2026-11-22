from backend.core.request_registry import (
    ClientGenerationMetadata,
    RequestRegistry,
    RequestRoute,
)
from backend.core.permissions import (
    permission_denied_reason,
    permission_minimum_role,
)
from backend.features.session.models import WebSocketSession
from backend.features.sheet_access import service as sheet_access_service
from backend.features.sheet_admin.sheets import service
from backend.features.sheet_admin.sheets.schema import (
    AddInstancedSheetProficiencyUses,
    AdjustInstancedSheetResource,
    CreateInstancedSheet,
    CreateInstancedSheetActionBridge,
    CreateInstancedSheetItemBridge,
    CreateInstancedSheetProficiencyBridge,
    CreateSheetFromInstance,
    CreateSheetActionBridge,
    CreateSheetItemBridge,
    CreateSheetProficiencyBridge,
    CreateSheet,
    DeleteInstancedSheet,
    DeleteSheetActionBridge,
    DeleteSheetItemBridge,
    DeleteSheetProficiencyBridge,
    DeleteSheet,
    DeleteInstancedSheetActionBridge,
    DeleteInstancedSheetItemBridge,
    DeleteInstancedSheetProficiencyBridge,
    MoveInstancedSheetItem,
    SetInstancedSheetNotes,
    SetInstancedSheetProficiencyCap,
    SetInstancedSheetProfile,
    SetInstancedSheetResource,
    SetSheetNotes,
    UpdateSheetActionBridge,
    UpdateSheetItemBridge,
    UpdateSheetProficiencyBridge,
    UpdateSheet,
    UpdateInstancedSheetActionBridge,
    UpdateInstancedSheetItemBridge,
    UpdateInstancedSheetProficiencyBridge,
)
from backend.features.session.service import websocket_sessions
from backend.features.xp_tracker import service as xp_tracker_service
from backend.protocol.socket import SheetAccessCodesEvent, StatePatchEvent, XpTrackerEvent


class CreateSheetRoute(RequestRoute[CreateSheet]):
    type_name = "create_sheet"
    request_model = CreateSheet
    emitted_event_models = (StatePatchEvent,)
    minimum_role = "dm"
    client_generation = ClientGenerationMetadata(
        namespace="sheetAdminSheets",
        method_name="createSheet",
    )

    async def handle(self, session: WebSocketSession, request: CreateSheet) -> None:
        await service.create_typed_sheet(request)


class UpdateSheetRoute(RequestRoute[UpdateSheet]):
    type_name = "update_sheet"
    request_model = UpdateSheet
    emitted_event_models = (StatePatchEvent,)
    minimum_role = "dm"
    client_generation = ClientGenerationMetadata(
        namespace="sheetAdminSheets",
        method_name="updateSheet",
    )

    async def handle(self, session: WebSocketSession, request: UpdateSheet) -> None:
        await service.update_typed_sheet(request)


class DeleteSheetRoute(RequestRoute[DeleteSheet]):
    type_name = "delete_sheet"
    request_model = DeleteSheet
    emitted_event_models = (StatePatchEvent,)
    minimum_role = "dm"
    client_generation = ClientGenerationMetadata(
        namespace="sheetAdminSheets",
        method_name="deleteSheet",
    )

    async def handle(self, session: WebSocketSession, request: DeleteSheet) -> None:
        await service.delete_typed_sheet(request)


class SetSheetNotesRoute(RequestRoute[SetSheetNotes]):
    type_name = "set_sheet_notes"
    request_model = SetSheetNotes
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("notes_edit")
    permission_denied_reason = permission_denied_reason("notes_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetAdminNotes",
        method_name="setSheetNotes",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: SetSheetNotes,
    ) -> None:
        await service.set_sheet_notes(request)


class SetInstancedSheetProficiencyCapRoute(RequestRoute[SetInstancedSheetProficiencyCap]):
    type_name = "set_instanced_sheet_proficiency_cap"
    request_model = SetInstancedSheetProficiencyCap
    emitted_event_models = (StatePatchEvent,)
    minimum_role = "dm"
    client_generation = ClientGenerationMetadata(
        namespace="sheetAdminSheets",
        method_name="setInstancedSheetProficiencyCap",
    )

    async def handle(
        self, session: WebSocketSession, request: SetInstancedSheetProficiencyCap
    ) -> None:
        await service.set_instanced_sheet_proficiency_cap(request)


class SetInstancedSheetNotesRoute(RequestRoute[SetInstancedSheetNotes]):
    type_name = "set_instanced_sheet_notes"
    request_model = SetInstancedSheetNotes
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("instance_notes_edit")
    permission_denied_reason = permission_denied_reason("instance_notes_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceNotes",
        method_name="setInstancedSheetNotes",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: SetInstancedSheetNotes,
    ) -> None:
        sheet_access_service.ensure_session_can_access_instance(
            session,
            request.instance_id,
        )
        await service.set_instanced_sheet_notes(request)


class SetInstancedSheetProfileRoute(RequestRoute[SetInstancedSheetProfile]):
    type_name = "set_instanced_sheet_profile"
    request_model = SetInstancedSheetProfile
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("instance_profile_edit")
    permission_denied_reason = permission_denied_reason("instance_profile_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceProfile",
        method_name="setInstancedSheetProfile",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: SetInstancedSheetProfile,
    ) -> None:
        sheet_access_service.ensure_session_can_access_instance(
            session,
            request.instance_id,
        )
        await service.set_instanced_sheet_profile(request)


class SetInstancedSheetResourceRoute(RequestRoute[SetInstancedSheetResource]):
    type_name = "set_instanced_sheet_resource"
    request_model = SetInstancedSheetResource
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("resource_edit")
    permission_denied_reason = permission_denied_reason("resource_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceResources",
        method_name="setInstancedSheetResource",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: SetInstancedSheetResource,
    ) -> None:
        sheet_access_service.ensure_session_can_access_instance(
            session,
            request.instance_id,
        )
        await service.set_instanced_sheet_resource(request)


class AdjustInstancedSheetResourceRoute(RequestRoute[AdjustInstancedSheetResource]):
    type_name = "adjust_instanced_sheet_resource"
    request_model = AdjustInstancedSheetResource
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("resource_edit")
    permission_denied_reason = permission_denied_reason("resource_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceResources",
        method_name="adjustInstancedSheetResource",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: AdjustInstancedSheetResource,
    ) -> None:
        sheet_access_service.ensure_session_can_access_instance(
            session,
            request.instance_id,
        )
        await service.adjust_instanced_sheet_resource(request)


class CreateInstancedSheetRoute(RequestRoute[CreateInstancedSheet]):
    type_name = "create_instanced_sheet"
    request_model = CreateInstancedSheet
    emitted_event_models = (StatePatchEvent, SheetAccessCodesEvent)
    minimum_role = "dm"
    client_generation = ClientGenerationMetadata(
        namespace="sheetAdminSheets",
        method_name="instantiateSheet",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: CreateInstancedSheet,
    ) -> None:
        response = await service.instantiate_sheet(request)
        if response is not None:
            await websocket_sessions.send(session, response)


class DeleteInstancedSheetRoute(RequestRoute[DeleteInstancedSheet]):
    type_name = "delete_instanced_sheet"
    request_model = DeleteInstancedSheet
    emitted_event_models = (StatePatchEvent, SheetAccessCodesEvent, XpTrackerEvent)
    minimum_role = "dm"
    client_generation = ClientGenerationMetadata(
        namespace="sheetAdminSheets",
        method_name="deleteInstancedSheet",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: DeleteInstancedSheet,
    ) -> None:
        await service.delete_instanced_sheet(request)
        await websocket_sessions.send(
            session,
            await sheet_access_service.list_sheet_access_codes(
                request_id=request.request_id,
            ),
        )
        await websocket_sessions.broadcast_per_session(
            lambda target_session: xp_tracker_service.build_xp_tracker(
                role=target_session.role,
                assigned_instance_id=target_session.assigned_instance_id,
            )
        )


class CreateSheetFromInstanceRoute(RequestRoute[CreateSheetFromInstance]):
    type_name = "create_sheet_from_instance"
    request_model = CreateSheetFromInstance
    emitted_event_models = (StatePatchEvent,)
    minimum_role = "dm"
    client_generation = ClientGenerationMetadata(
        namespace="sheetAdminSheets",
        method_name="createSheetFromInstance",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: CreateSheetFromInstance,
    ) -> None:
        await service.create_sheet_from_instance(request)


class CreateSheetActionBridgeRoute(RequestRoute[CreateSheetActionBridge]):
    type_name = "create_sheet_action_bridge"
    request_model = CreateSheetActionBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = "dm"
    client_generation = ClientGenerationMetadata(
        namespace="sheetActionBridges",
        method_name="attachAction",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: CreateSheetActionBridge,
    ) -> None:
        await service.attach_sheet_action(request)


class UpdateSheetActionBridgeRoute(RequestRoute[UpdateSheetActionBridge]):
    type_name = "update_sheet_action_bridge"
    request_model = UpdateSheetActionBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = "dm"
    client_generation = ClientGenerationMetadata(
        namespace="sheetActionBridges",
        method_name="relinkAction",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: UpdateSheetActionBridge,
    ) -> None:
        await service.relink_sheet_action(request)


class DeleteSheetActionBridgeRoute(RequestRoute[DeleteSheetActionBridge]):
    type_name = "delete_sheet_action_bridge"
    request_model = DeleteSheetActionBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = "dm"
    client_generation = ClientGenerationMetadata(
        namespace="sheetActionBridges",
        method_name="detachAction",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: DeleteSheetActionBridge,
    ) -> None:
        await service.detach_sheet_action(request)


class CreateInstancedSheetActionBridgeRoute(
    RequestRoute[CreateInstancedSheetActionBridge]
):
    type_name = "create_instanced_sheet_action_bridge"
    request_model = CreateInstancedSheetActionBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = "dm"
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceActionBridges",
        method_name="attachAction",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: CreateInstancedSheetActionBridge,
    ) -> None:
        await service.attach_instanced_sheet_action(request)


class UpdateInstancedSheetActionBridgeRoute(
    RequestRoute[UpdateInstancedSheetActionBridge]
):
    type_name = "update_instanced_sheet_action_bridge"
    request_model = UpdateInstancedSheetActionBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = "dm"
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceActionBridges",
        method_name="relinkAction",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: UpdateInstancedSheetActionBridge,
    ) -> None:
        await service.relink_instanced_sheet_action(request)


class DeleteInstancedSheetActionBridgeRoute(
    RequestRoute[DeleteInstancedSheetActionBridge]
):
    type_name = "delete_instanced_sheet_action_bridge"
    request_model = DeleteInstancedSheetActionBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = "dm"
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceActionBridges",
        method_name="detachAction",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: DeleteInstancedSheetActionBridge,
    ) -> None:
        await service.detach_instanced_sheet_action(request)


class CreateSheetItemBridgeRoute(RequestRoute[CreateSheetItemBridge]):
    type_name = "create_sheet_item_bridge"
    request_model = CreateSheetItemBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("equipment_edit")
    permission_denied_reason = permission_denied_reason("equipment_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetItemBridges",
        method_name="attachItem",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: CreateSheetItemBridge,
    ) -> None:
        await service.attach_sheet_item(request)


class UpdateSheetItemBridgeRoute(RequestRoute[UpdateSheetItemBridge]):
    type_name = "update_sheet_item_bridge"
    request_model = UpdateSheetItemBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("equipment_edit")
    permission_denied_reason = permission_denied_reason("equipment_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetItemBridges",
        method_name="updateAttachedItem",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: UpdateSheetItemBridge,
    ) -> None:
        await service.update_attached_sheet_item(request)


class DeleteSheetItemBridgeRoute(RequestRoute[DeleteSheetItemBridge]):
    type_name = "delete_sheet_item_bridge"
    request_model = DeleteSheetItemBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("equipment_edit")
    permission_denied_reason = permission_denied_reason("equipment_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetItemBridges",
        method_name="detachItem",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: DeleteSheetItemBridge,
    ) -> None:
        await service.detach_sheet_item(request)


class CreateInstancedSheetItemBridgeRoute(
    RequestRoute[CreateInstancedSheetItemBridge]
):
    type_name = "create_instanced_sheet_item_bridge"
    request_model = CreateInstancedSheetItemBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("equipment_edit")
    permission_denied_reason = permission_denied_reason("equipment_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceItems",
        method_name="attachItem",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: CreateInstancedSheetItemBridge,
    ) -> None:
        await service.attach_instanced_sheet_item(request)


class UpdateInstancedSheetItemBridgeRoute(
    RequestRoute[UpdateInstancedSheetItemBridge]
):
    type_name = "update_instanced_sheet_item_bridge"
    request_model = UpdateInstancedSheetItemBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("equipment_edit")
    permission_denied_reason = permission_denied_reason("equipment_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceItems",
        method_name="updateAttachedItem",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: UpdateInstancedSheetItemBridge,
    ) -> None:
        await service.update_instanced_sheet_item(request)


class DeleteInstancedSheetItemBridgeRoute(
    RequestRoute[DeleteInstancedSheetItemBridge]
):
    type_name = "delete_instanced_sheet_item_bridge"
    request_model = DeleteInstancedSheetItemBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("equipment_edit")
    permission_denied_reason = permission_denied_reason("equipment_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceItems",
        method_name="detachItem",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: DeleteInstancedSheetItemBridge,
    ) -> None:
        await service.detach_instanced_sheet_item(request)


class MoveInstancedSheetItemRoute(RequestRoute[MoveInstancedSheetItem]):
    type_name = "move_instanced_sheet_item"
    request_model = MoveInstancedSheetItem
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("equipment_use")
    permission_denied_reason = permission_denied_reason("equipment_use")
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceItems",
        method_name="moveItem",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: MoveInstancedSheetItem,
    ) -> None:
        sheet_access_service.ensure_session_can_access_instance(
            session,
            request.instance_id,
        )
        await service.move_instanced_sheet_item(request)


class CreateSheetProficiencyBridgeRoute(RequestRoute[CreateSheetProficiencyBridge]):
    type_name = "create_sheet_proficiency_bridge"
    request_model = CreateSheetProficiencyBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("proficiency_edit")
    permission_denied_reason = permission_denied_reason("proficiency_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetProficiencyBridges",
        method_name="linkProficiency",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: CreateSheetProficiencyBridge,
    ) -> None:
        await service.link_sheet_proficiency(request)


class UpdateSheetProficiencyBridgeRoute(RequestRoute[UpdateSheetProficiencyBridge]):
    type_name = "update_sheet_proficiency_bridge"
    request_model = UpdateSheetProficiencyBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("proficiency_edit")
    permission_denied_reason = permission_denied_reason("proficiency_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetProficiencyBridges",
        method_name="updateLinkedProficiency",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: UpdateSheetProficiencyBridge,
    ) -> None:
        await service.update_linked_sheet_proficiency(request)


class DeleteSheetProficiencyBridgeRoute(RequestRoute[DeleteSheetProficiencyBridge]):
    type_name = "delete_sheet_proficiency_bridge"
    request_model = DeleteSheetProficiencyBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("proficiency_edit")
    permission_denied_reason = permission_denied_reason("proficiency_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetProficiencyBridges",
        method_name="unlinkProficiency",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: DeleteSheetProficiencyBridge,
    ) -> None:
        await service.unlink_sheet_proficiency(request)


class CreateInstancedSheetProficiencyBridgeRoute(
    RequestRoute[CreateInstancedSheetProficiencyBridge]
):
    type_name = "create_instanced_sheet_proficiency_bridge"
    request_model = CreateInstancedSheetProficiencyBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("proficiency_edit")
    permission_denied_reason = permission_denied_reason("proficiency_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceProficiencyBridges",
        method_name="linkProficiency",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: CreateInstancedSheetProficiencyBridge,
    ) -> None:
        await service.link_instanced_sheet_proficiency(request)


class UpdateInstancedSheetProficiencyBridgeRoute(
    RequestRoute[UpdateInstancedSheetProficiencyBridge]
):
    type_name = "update_instanced_sheet_proficiency_bridge"
    request_model = UpdateInstancedSheetProficiencyBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("proficiency_edit")
    permission_denied_reason = permission_denied_reason("proficiency_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceProficiencyBridges",
        method_name="updateLinkedProficiency",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: UpdateInstancedSheetProficiencyBridge,
    ) -> None:
        await service.update_linked_instanced_sheet_proficiency(request)


class AddInstancedSheetProficiencyUsesRoute(
    RequestRoute[AddInstancedSheetProficiencyUses]
):
    type_name = "add_instanced_sheet_proficiency_uses"
    request_model = AddInstancedSheetProficiencyUses
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("proficiency_use_add")
    permission_denied_reason = permission_denied_reason("proficiency_use_add")
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceProficiencyBridges",
        method_name="addUses",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: AddInstancedSheetProficiencyUses,
    ) -> None:
        sheet_access_service.ensure_session_can_access_instance(
            session,
            request.instance_id,
        )
        await service.add_instanced_sheet_proficiency_uses(request)


class DeleteInstancedSheetProficiencyBridgeRoute(
    RequestRoute[DeleteInstancedSheetProficiencyBridge]
):
    type_name = "delete_instanced_sheet_proficiency_bridge"
    request_model = DeleteInstancedSheetProficiencyBridge
    emitted_event_models = (StatePatchEvent,)
    minimum_role = permission_minimum_role("proficiency_edit")
    permission_denied_reason = permission_denied_reason("proficiency_edit")
    client_generation = ClientGenerationMetadata(
        namespace="sheetInstanceProficiencyBridges",
        method_name="unlinkProficiency",
    )

    async def handle(
        self,
        session: WebSocketSession,
        request: DeleteInstancedSheetProficiencyBridge,
    ) -> None:
        await service.unlink_instanced_sheet_proficiency(request)


def register_routes(registry: RequestRegistry) -> None:
    registry.register(CreateSheetRoute())
    registry.register(UpdateSheetRoute())
    registry.register(DeleteSheetRoute())
    registry.register(SetSheetNotesRoute())
    registry.register(SetInstancedSheetNotesRoute())
    registry.register(SetInstancedSheetProficiencyCapRoute())
    registry.register(SetInstancedSheetProfileRoute())
    registry.register(SetInstancedSheetResourceRoute())
    registry.register(AdjustInstancedSheetResourceRoute())
    registry.register(CreateInstancedSheetRoute())
    registry.register(DeleteInstancedSheetRoute())
    registry.register(CreateSheetFromInstanceRoute())
    registry.register(CreateSheetActionBridgeRoute())
    registry.register(UpdateSheetActionBridgeRoute())
    registry.register(DeleteSheetActionBridgeRoute())
    registry.register(CreateInstancedSheetActionBridgeRoute())
    registry.register(UpdateInstancedSheetActionBridgeRoute())
    registry.register(DeleteInstancedSheetActionBridgeRoute())
    registry.register(CreateSheetItemBridgeRoute())
    registry.register(UpdateSheetItemBridgeRoute())
    registry.register(DeleteSheetItemBridgeRoute())
    registry.register(CreateInstancedSheetItemBridgeRoute())
    registry.register(UpdateInstancedSheetItemBridgeRoute())
    registry.register(DeleteInstancedSheetItemBridgeRoute())
    registry.register(MoveInstancedSheetItemRoute())
    registry.register(CreateSheetProficiencyBridgeRoute())
    registry.register(UpdateSheetProficiencyBridgeRoute())
    registry.register(DeleteSheetProficiencyBridgeRoute())
    registry.register(CreateInstancedSheetProficiencyBridgeRoute())
    registry.register(UpdateInstancedSheetProficiencyBridgeRoute())
    registry.register(AddInstancedSheetProficiencyUsesRoute())
    registry.register(DeleteInstancedSheetProficiencyBridgeRoute())
