// SPDX-License-Identifier: MIT
pragma solidity 0.8.30;

interface ISettlement {
    function foodTrace() external view returns (address);
    function hasOrder(uint256 id) external view returns (bool);
}

/// @notice A single inspection and buyer receipt per batch. All fields are public.
contract FoodTrace {
    enum Role { None, Producer, Inspector, Buyer }
    enum Status { Pending, Passed, Failed, Received }

    struct Food {
        uint256 id;
        string name;
        string origin;
        uint256 productionDate;
        address producer;
        address buyer;
        address inspector;
        bytes32 orderHash;
        Status status;
        string note;
    }

    address public immutable admin;
    ISettlement public settlement;
    uint256 public foodCount;
    mapping(address => Role) public roles;
    mapping(uint256 => Food) private foods;
    mapping(bytes32 => bool) private usedReferences;

    event SettlementBound(address indexed settlement);
    event RoleAssigned(address indexed account, Role role);
    event FoodRegistered(
        uint256 indexed id, address indexed producer, address indexed buyer,
        address inspector, bytes32 orderHash
    );
    event FoodInspected(uint256 indexed id, address indexed inspector, bool passed, string note);
    event ReceiptConfirmed(uint256 indexed id, address indexed buyer);

    constructor() {
        admin = msg.sender;
    }

    modifier onlyAdmin() {
        require(msg.sender == admin, "Admin only");
        _;
    }

    /// @notice Permanently pair this registry with its matching settlement instance.
    function bindSettlement(address target) external onlyAdmin {
        require(address(settlement) == address(0), "Already bound");
        require(target.code.length > 0, "Settlement must be a contract");
        require(ISettlement(target).foodTrace() == address(this), "Wrong registry");
        settlement = ISettlement(target);
        emit SettlementBound(target);
    }

    /// @dev Setting the role to None revokes signing rights for future actions.
    function setRole(address account, Role role) external onlyAdmin {
        require(account != address(0), "Zero account");
        roles[account] = role;
        emit RoleAssigned(account, role);
    }

    /// @param orderHash keccak256 of the trimmed uppercase order reference in UTF-8.
    /// Its scope is this producer/buyer pair, and it does not conceal predictable IDs.
    function registerFood(
        string calldata name, string calldata origin, uint256 productionDate,
        address buyer, address inspector, bytes32 orderHash
    ) external returns (uint256 id) {
        require(roles[msg.sender] == Role.Producer, "Producer only");
        // Each address holds only one role, making all three parties distinct.
        require(roles[buyer] == Role.Buyer, "Invalid buyer");
        require(roles[inspector] == Role.Inspector, "Invalid inspector");
        require(bytes(name).length > 0 && bytes(name).length <= 96, "Invalid name");
        require(bytes(origin).length > 0 && bytes(origin).length <= 96, "Invalid origin");
        require(productionDate != 0 && productionDate <= block.timestamp, "Invalid date");
        require(orderHash != bytes32(0), "Empty reference");
        bytes32 key = keccak256(abi.encode(msg.sender, buyer, orderHash));
        require(!usedReferences[key], "Duplicate reference");
        usedReferences[key] = true;
        id = ++foodCount;
        Food storage f = foods[id];
        f.id = id;
        f.name = name;
        f.origin = origin;
        f.productionDate = productionDate;
        f.producer = msg.sender;
        f.buyer = buyer;
        f.inspector = inspector;
        f.orderHash = orderHash;
        emit FoodRegistered(id, msg.sender, buyer, inspector, orderHash);
    }

    function inspectFood(uint256 id, bool passed, string calldata note) external {
        Food storage f = _food(id);
        require(msg.sender == f.inspector && roles[msg.sender] == Role.Inspector,
            "Assigned inspector only");
        require(f.status == Status.Pending, "Already inspected");
        require(address(settlement) != address(0) && settlement.hasOrder(id),
            "Order required");
        require(bytes(note).length <= 192, "Note too long");
        f.status = passed ? Status.Passed : Status.Failed;
        f.note = note;
        emit FoodInspected(id, msg.sender, passed, note);
    }

    function confirmReceipt(uint256 id) external {
        Food storage f = _food(id);
        require(msg.sender == f.buyer && roles[msg.sender] == Role.Buyer,
            "Assigned buyer only");
        require(f.status == Status.Passed, "Passed inspection required");
        f.status = Status.Received;
        emit ReceiptConfirmed(id, msg.sender);
    }

    function getFood(uint256 id) external view returns (Food memory) {
        return _food(id);
    }

    function _food(uint256 id) private view returns (Food storage f) {
        require(id > 0 && id <= foodCount, "Unknown batch");
        f = foods[id];
    }
}
