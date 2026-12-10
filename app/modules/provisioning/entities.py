from typing import Any

from structlog import get_logger

from integrations.sentinel import log_to_sentinel
from utils import filters

logger = get_logger()


def provision_entities(
    function,
    entities,
    execute=True,
    integration_name="Unspecified",
    operation_name="Processing",
    entity_name="Entity",
    display_key=None,
    **kwargs,
):
    """Provision entities in the specified integration's operation.

    Args:
        function (function): The function to execute for each entity.
        entities (list): The list of entities to provision.
        execute (bool, optional): Whether to execute the operation. Defaults to True.
        integration_name (str, optional): The name of the integration. Defaults to "unspecified".
        operation_name (str, optional): The name of the operation. Defaults to "processing".
        entity_name (str, optional): The name of the entity. Defaults to "entity(ies)".
        display_key (str, optional): The key to display in the logs. Defaults to None.
        **kwargs: Additional keyword arguments to pass to the function.

    Returns:
        list: A list of created entities objects.
    """
    log = logger.bind(
        integration=integration_name,
        operation=operation_name,
        entity=entity_name,
    )
    provisioned_entities: list[dict] = []
    if not entities:
        log.info(
            "provision_entities_no_entities_to_process",
        )
        return provisioned_entities

    log.info(
        "provision_entities_started",
        entities_count=len(entities),
    )

    for entity in entities:
        event = {
            "name": "provision_entities",
            "integration": integration_name,
            "entity": entity_name,
            "operation": operation_name,
            "status": "dry_run",
        }
        entity_string = filters.get_nested_value(entity, display_key) if display_key else entity
        if execute:
            response = function(**entity, **kwargs)
            if response:
                log.info(
                    "provision_entity_successful",
                    entity_value=entity_string,
                )
                event["status"] = "successful"
                _log_provision_event(event, entity)
                provisioned_entities.append({"entity": entity, "response": response})
            else:
                event["status"] = "failed"
                log.error(
                    "provision_entity_failed",
                    entity_value=entity_string,
                )
                _log_provision_event(event, entity)
        else:
            log.info(
                "provision_entity_dry_run",
                entity_value=entity_string,
            )
            _log_provision_event(event, entity)
            provisioned_entities.append({"entity": entity, "response": None})

    log.info(
        "provision_entities_completed",
        provisioned_entities_count=len(provisioned_entities),
    )

    return provisioned_entities


def _log_provision_event(event: dict[str, str], entity: dict[str, Any]) -> None:
    """Send one ``provision_entities`` event: flat names on the line, the whole record to the classic table.

    The line names the affected account and group by the addresses the alert rules show
    (decisions/observability.md, the provisioning exception); the classic payload is unchanged.
    """
    line = {key: value for key, value in event.items() if key != "name"}
    for field, source in (("user", "log_user_name"), ("group", "log_group_name")):
        if isinstance(entity.get(source), str):
            line[field] = entity[source]
    log_to_sentinel("provision_entities", line, classic_payload={"event": dict(event), "message": {"entity": entity}})
