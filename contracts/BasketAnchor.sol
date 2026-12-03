// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

/// @title BasketAnchor — onchain registry for StockPilot basket digests.
/// @notice Anyone can publish the SHA-256 digest of a StockPilot basket
///         (the canonical JSON payload shown on the dashboard). Publishing
///         is a real, countable onchain action: it timestamps who committed
///         to which basket composition, so baskets can be audited later
///         against the agent's public history. No funds, no custody, no
///         trading — a research commitment device only.
/// @dev Deployable to Base Sepolia (testnet entries are judged equally in
///      Stocks Maxxing) or Base mainnet. Deploy with any standard tool
///      (Foundry `forge create`, Remix) — no constructor arguments.
contract BasketAnchor {
    event BasketPublished(
        address indexed publisher,
        bytes32 indexed digest,
        string basketName,
        string uri,
        uint256 timestamp
    );

    /// @notice First publisher of a digest (a digest can only be claimed once).
    mapping(bytes32 => address) public publisherOf;
    /// @notice Block timestamp when a digest was first published.
    mapping(bytes32 => uint256) public publishedAt;
    /// @notice Total baskets ever published.
    uint256 public totalPublished;

    /// @param digest     SHA-256 digest of the basket payload (from the dashboard / agent output).
    /// @param basketName Human-readable basket name, e.g. "Momentum Basket".
    /// @param uri        Link to the basket snapshot (dashboard share link or IPFS).
    function publishBasket(bytes32 digest, string calldata basketName, string calldata uri) external {
        require(digest != bytes32(0), "empty digest");
        require(publisherOf[digest] == address(0), "digest already published");
        publisherOf[digest] = msg.sender;
        publishedAt[digest] = block.timestamp;
        totalPublished += 1;
        emit BasketPublished(msg.sender, digest, basketName, uri, block.timestamp);
    }
}
