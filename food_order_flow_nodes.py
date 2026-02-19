#
# Copyright (c) 2024-2026, Daily
#
# SPDX-License-Identifier: BSD 2-Clause License
#

"""Node definitions for a dynamic food-ordering flow using pipecat-flows."""

from datetime import datetime, timedelta

from loguru import logger
from pipecat_flows import (
    FlowArgs,
    FlowManager,
    FlowResult,
    FlowsFunctionSchema,
    NodeConfig,
)


class PizzaOrderResult(FlowResult):
    size: str
    type: str
    price: float


class SushiOrderResult(FlowResult):
    count: int
    type: str
    price: float


class DeliveryEstimateResult(FlowResult):
    time: str


async def check_kitchen_status(action: dict, flow_manager: FlowManager) -> None:
    """Pre-action hook before order routing."""
    logger.info("Checking kitchen status")


def create_initial_node() -> NodeConfig:
    """Initial node: greet and route to pizza or sushi."""

    async def choose_pizza(args: FlowArgs, flow_manager: FlowManager) -> tuple[None, NodeConfig]:
        return None, create_pizza_node()

    async def choose_sushi(args: FlowArgs, flow_manager: FlowManager) -> tuple[None, NodeConfig]:
        return None, create_sushi_node()

    choose_pizza_func = FlowsFunctionSchema(
        name="choose_pizza",
        handler=choose_pizza,
        description="User wants to order pizza. Start the pizza order flow.",
        properties={},
        required=[],
    )

    choose_sushi_func = FlowsFunctionSchema(
        name="choose_sushi",
        handler=choose_sushi,
        description="User wants to order sushi. Start the sushi order flow.",
        properties={},
        required=[],
    )

    return NodeConfig(
        name="initial",
        respond_immediately=True,
        role_messages=[
            {
                "role": "system",
                "content": (
                    "You are an order-taking assistant. You must always use available functions "
                    "to progress the conversation. This is a phone conversation and your responses "
                    "will be converted to audio. Keep it friendly and concise. Avoid special "
                    "characters and emojis."
                ),
            }
        ],
        task_messages=[
            {
                "role": "system",
                "content": (
                    "Greet the caller and ask whether they want pizza or sushi. Wait for user intent "
                    "and then call one of the available functions."
                ),
            }
        ],
        pre_actions=[
            {
                "type": "function",
                "handler": check_kitchen_status,
            }
        ],
        functions=[choose_pizza_func, choose_sushi_func],
    )


def create_pizza_node() -> NodeConfig:
    """Collect pizza details and store order in state."""

    async def select_pizza_order(
        args: FlowArgs, flow_manager: FlowManager
    ) -> tuple[PizzaOrderResult, NodeConfig]:
        size = args["size"]
        pizza_type = args["type"]

        base_price = {"small": 10.0, "medium": 15.0, "large": 20.0}
        price = base_price[size]

        flow_manager.state["order"] = {
            "type": "pizza",
            "size": size,
            "pizza_type": pizza_type,
            "price": price,
        }

        return PizzaOrderResult(size=size, type=pizza_type, price=price), create_confirmation_node()

    select_pizza_func = FlowsFunctionSchema(
        name="select_pizza_order",
        handler=select_pizza_order,
        description="Record pizza size and type.",
        properties={
            "size": {
                "type": "string",
                "enum": ["small", "medium", "large"],
                "description": "Size of pizza",
            },
            "type": {
                "type": "string",
                "enum": ["pepperoni", "cheese", "supreme", "vegetarian"],
                "description": "Pizza type",
            },
        },
        required=["size", "type"],
    )

    return NodeConfig(
        name="choose_pizza",
        task_messages=[
            {
                "role": "system",
                "content": (
                    "Handle a pizza order. Use select_pizza_order only after user provides both size "
                    "and type. Pricing: small 10, medium 15, large 20."
                ),
            }
        ],
        functions=[select_pizza_func],
    )


def create_sushi_node() -> NodeConfig:
    """Collect sushi details and store order in state."""

    async def select_sushi_order(
        args: FlowArgs, flow_manager: FlowManager
    ) -> tuple[SushiOrderResult, NodeConfig]:
        count = args["count"]
        roll_type = args["type"]
        price = count * 8.0

        flow_manager.state["order"] = {
            "type": "sushi",
            "count": count,
            "roll_type": roll_type,
            "price": price,
        }

        return SushiOrderResult(count=count, type=roll_type, price=price), create_confirmation_node()

    select_sushi_func = FlowsFunctionSchema(
        name="select_sushi_order",
        handler=select_sushi_order,
        description="Record sushi roll count and type.",
        properties={
            "count": {
                "type": "integer",
                "minimum": 1,
                "maximum": 10,
                "description": "Number of rolls",
            },
            "type": {
                "type": "string",
                "enum": ["california", "spicy tuna", "rainbow", "dragon"],
                "description": "Roll type",
            },
        },
        required=["count", "type"],
    )

    return NodeConfig(
        name="choose_sushi",
        task_messages=[
            {
                "role": "system",
                "content": (
                    "Handle a sushi order. Use select_sushi_order only after user provides both roll "
                    "count and type. Pricing: 8 per roll."
                ),
            }
        ],
        functions=[select_sushi_func],
    )


def create_confirmation_node() -> NodeConfig:
    """Confirm order and route to completion or revision."""

    async def complete_order(args: FlowArgs, flow_manager: FlowManager) -> tuple[None, NodeConfig]:
        return None, create_end_node()

    async def revise_order(args: FlowArgs, flow_manager: FlowManager) -> tuple[None, NodeConfig]:
        return None, create_initial_node()

    complete_order_func = FlowsFunctionSchema(
        name="complete_order",
        handler=complete_order,
        description="User confirms order is correct.",
        properties={},
        required=[],
    )

    revise_order_func = FlowsFunctionSchema(
        name="revise_order",
        handler=revise_order,
        description="User wants to change the order.",
        properties={},
        required=[],
    )

    return NodeConfig(
        name="confirm",
        task_messages=[
            {
                "role": "system",
                "content": (
                    "Read back the order clearly and ask if they want to confirm or revise. "
                    "Use complete_order for confirmation and revise_order for changes."
                ),
            }
        ],
        functions=[complete_order_func, revise_order_func],
    )


def create_end_node() -> NodeConfig:
    """End node for polite call completion."""
    return NodeConfig(
        name="end",
        task_messages=[
            {
                "role": "system",
                "content": "Thank the user for the order and end the call politely.",
            }
        ],
        post_actions=[{"type": "end_conversation"}],
    )


def create_global_functions() -> list[FlowsFunctionSchema]:
    """Global flow functions available across all nodes."""

    async def get_delivery_estimate(
        args: FlowArgs, flow_manager: FlowManager
    ) -> tuple[DeliveryEstimateResult, None]:
        delivery_time = datetime.now() + timedelta(minutes=30)
        return DeliveryEstimateResult(time=delivery_time.strftime("%I:%M %p")), None

    return [
        FlowsFunctionSchema(
            name="get_delivery_estimate",
            handler=get_delivery_estimate,
            description="Get an estimated delivery time for the current order.",
            properties={},
            required=[],
        )
    ]
