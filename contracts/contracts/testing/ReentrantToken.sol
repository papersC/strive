// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;
import "@openzeppelin/contracts/token/ERC20/ERC20.sol";
/// @notice Adversarial token used only in tests: re-enters the vault with a prepared call during transfer.
contract ReentrantToken is ERC20 {
    address public vault; bytes public payload; bool public armed;
    constructor() ERC20("Evil", "EVL") {}
    function mint(address to, uint256 a) external { _mint(to, a); }
    function arm(address v, bytes calldata p) external { vault = v; payload = p; armed = true; }
    function _update(address from, address to, uint256 value) internal override {
        super._update(from, to, value);
        if (armed && from == vault) {
            armed = false; (bool ok, bytes memory ret) = vault.call(payload);
            if (!ok) { assembly { revert(add(ret, 32), mload(ret)) } }
        }
    }
}
