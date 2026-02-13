"""Factory helpers for wiring episodic memory components."""

import logging

from pydantic import InstanceOf

from memmachine.common.configuration.episodic_config import EpisodicMemoryConf
from memmachine.common.resource_manager import CommonResourceManager

from .episodic_memory import EpisodicMemoryParams
from .long_term_memory.long_term_memory import LongTermMemory
from .long_term_memory.service_locator import (
    long_term_memory_params_from_config,
)
from .short_term_memory.service_locator import (
    short_term_memory_params_from_config,
)
from .short_term_memory.short_term_memory import ShortTermMemory

logger = logging.getLogger(__name__)


async def episodic_memory_params_from_config(
    config: EpisodicMemoryConf,
    resource_manager: InstanceOf[CommonResourceManager],
) -> EpisodicMemoryParams:
    """Create EpisodicMemoryParams from configuration and resource manager."""
    long_term_memory: LongTermMemory | None = None
    secondary_long_term_memory: LongTermMemory | None = None
    if config.long_term_memory and config.long_term_memory_enabled:
        long_term_memory_params = await long_term_memory_params_from_config(
            config.long_term_memory,
            resource_manager,
        )
        # Main LTM is for the observer's collection/view
        long_term_memory = LongTermMemory(long_term_memory_params)

        # If there's an observer, we also need to write to the observed peer's collection
        if config.observer_peer_id != config.observed_peer_id:
            # Enforce observe_me: check if the observed peer allows observation
            observe_allowed = True
            try:
                peer_manager = await resource_manager.get_peer_manager()
                observed_peer = await peer_manager.get_peer(
                    workspace_id=config.workspace_id,
                    peer_id=config.observed_peer_id,
                )
                if observed_peer and not observed_peer.observe_me:
                    observe_allowed = False
                    logger.info(
                        "Peer %s has observe_me=False; skipping secondary LTM "
                        "for observer %s in workspace %s",
                        config.observed_peer_id,
                        config.observer_peer_id,
                        config.workspace_id,
                    )
            except Exception:
                # If we can't look up the peer (e.g. no PeerManager available),
                # default to allowing observation to avoid breaking existing flows.
                logger.debug(
                    "Could not check observe_me for peer %s; defaulting to allow",
                    config.observed_peer_id,
                    exc_info=True,
                )

            if observe_allowed:
                secondary_params = long_term_memory_params.model_copy()
                # In the secondary view, the observer IS the observed peer (direct owner)
                secondary_params.observer_peer_id = config.observed_peer_id
                secondary_params.observed_peer_id = config.observed_peer_id
                secondary_long_term_memory = LongTermMemory(secondary_params)

    short_term_memory: ShortTermMemory | None = None
    if config.short_term_memory and config.short_term_memory_enabled:
        short_term_memory_params = await short_term_memory_params_from_config(
            config.short_term_memory,
            resource_manager,
        )
        short_term_memory = await ShortTermMemory.create(short_term_memory_params)

    metrics_factory_id = config.metrics_factory_id or "prometheus"

    return EpisodicMemoryParams(
        session_key=config.session_key,
        metrics_factory=await resource_manager.get_metrics_factory(
            metrics_factory_id,
        ),
        long_term_memory=long_term_memory,
        secondary_long_term_memory=secondary_long_term_memory,
        short_term_memory=short_term_memory,
        workspace_id=config.workspace_id,
        observer_peer_id=config.observer_peer_id,
        observed_peer_id=config.observed_peer_id,
        enabled=config.enabled,
    )
