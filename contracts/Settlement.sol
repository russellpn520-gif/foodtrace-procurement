// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

import "./FoodTrace.sol";

/// @notice Buyer-authorised accounts payable. SGD cents are bookkeeping units.
/// No funds are held or transferred. The buyer sets the price once per batch.
contract Settlement {
    struct Order {
        uint256 amountCents;
        bool approved;
    }

    FoodTrace public immutable foodTrace;
    uint256 public constant MAX_AMOUNT_CENTS = 999_999_999_999;
    mapping(uint256 => Order) private orders;

    event OrderCreated(uint256 indexed id, address indexed buyer, uint256 amountCents);
    event PayableApproved(
        uint256 indexed id, address indexed buyer, address indexed producer, uint256 amountCents
    );

    constructor(address foodAddress) {
        require(foodAddress.code.length > 0, "Registry must be a contract");
        foodTrace = FoodTrace(foodAddress);
    }

    function createOrder(uint256 id, uint256 amountCents) external {
        FoodTrace.Food memory f = _buyerBatch(id);
        require(f.status == FoodTrace.Status.Pending, "Pending batch required");
        require(orders[id].amountCents == 0, "Order already exists");
        require(amountCents > 0 && amountCents <= MAX_AMOUNT_CENTS, "Invalid amount");
        orders[id].amountCents = amountCents;
        emit OrderCreated(id, msg.sender, amountCents);
    }

    function approvePayable(uint256 id) external {
        FoodTrace.Food memory f = _buyerBatch(id);
        Order storage order = orders[id];
        require(order.amountCents != 0, "Order required");
        require(!order.approved, "Already approved");
        require(f.status == FoodTrace.Status.Received, "Buyer receipt required");
        order.approved = true;
        emit PayableApproved(id, msg.sender, f.producer, order.amountCents);
    }

    /// @dev A zero amount means no purchase order has been recorded.
    function getOrder(uint256 id) external view returns (Order memory) {
        require(id > 0 && id <= foodTrace.foodCount(), "Unknown batch");
        return orders[id];
    }

    function hasOrder(uint256 id) external view returns (bool) {
        return orders[id].amountCents != 0;
    }

    function _buyerBatch(uint256 id) private view returns (FoodTrace.Food memory f) {
        require(address(foodTrace.settlement()) == address(this), "Unbound settlement");
        f = foodTrace.getFood(id);
        require(msg.sender == f.buyer && foodTrace.roles(msg.sender) == FoodTrace.Role.Buyer,
            "Assigned buyer only");
    }
}
