# Contract build and deployment

FoodTrace stores a batch and its inspection outcome. Settlement records a buyer's order and a one-time approval of a payable. No function holds, transfers or refunds money. All amounts are integer SGD cents. Only fictional order references, text and prices should be used on a public test network.

## Reproduce the artifacts

From the repository root, using Node 22 and npm, run

```sh
cd contracts
npm ci --ignore-scripts
npm run check
cd ..
python -m pytest -q -s tests/test_contracts.py
```

The Python command uses the dependencies in the project requirements. Tests execute the compiled bytecode on a local PyEVM chain. They never request wallet access. No node, faucet or RPC key is needed for the tests. The frontend and Web3.py read the same two checked-in JSON artifacts in `static/abi/`.

The check compares the artifacts to a fresh Solidity 0.8.30 build targeting Paris, with the optimizer enabled for 200 runs. The compiler script normalizes Windows line endings before computing source hashes. After an intentional source change, run `npm run compile` inside `contracts`, inspect the diff and rerun all tests. Each artifact includes creation bytecode, ABI, runtime bytecode template and immutable offsets. Constructor values fill those offsets at deployment.

## Sepolia setup

Use a separate test wallet and the Sepolia network, chain ID 11155111. The deploying address is the administrator. Select three distinct addresses for the producer, inspector and buyer. Each writer needs test ETH for gas. No one needs to share a secret or put a signing key in the app.

1. Deploy `FoodTrace` with no constructor arguments. Save its address, creation transaction hash and block number.
2. Deploy `Settlement` with that FoodTrace address as its single constructor argument. Save the new address and creation transaction hash.
3. From the administrator, call `FoodTrace.bindSettlement(settlementAddress)` once. Verify that `FoodTrace.settlement()` and `Settlement.foodTrace()` point to each other. Check the target before signing because the pairing cannot be replaced.
4. As administrator call `setRole(producer, 1)`, `setRole(inspector, 2)` and `setRole(buyer, 3)` on FoodTrace. Verify each with `roles(address)`. Role 0 revokes access. An assigned address that loses its role cannot complete its outstanding actions until restored.
5. Set `CHAIN_MODE=sepolia`, `FOOD_ADDRESS`, `SETTLEMENT_ADDRESS`, `DEPLOY_BLOCK` (the first deployment block), an HTTPS `RPC_URL` and the deployment database URL in the application environment. Restart the app. Use both deployment receipts and a successful paired read as evidence of deployment.

For manual deployment in Remix, place both source files in one directory, select compiler 0.8.30 with the settings above, and connect the browser wallet. Select each named contract for deployment. `ISettlement` is only an interface. The interface carries no bytecode.

## Acceptance sequence

| Step | Signer | Call | Expected event |
| --- | --- | --- | --- |
| 1 | Producer | `registerFood(name, origin, productionDate, buyer, inspector, orderHash)` | `FoodRegistered` yielding the batch ID |
| 2 | Assigned buyer | `createOrder(id, 50000)` | `OrderCreated` for SGD 500 |
| 3 | Assigned inspector | `inspectFood(id, true, "Sample passed")` | `FoodInspected` with a pass |
| 4 | Assigned buyer | `confirmReceipt(id)` | `ReceiptConfirmed` |
| 5 | Assigned buyer | `approvePayable(id)` | `PayableApproved` naming the producer and original amount |

Use a Unix timestamp in seconds, after zero and no later than the block time. Hash the trimmed uppercase order reference as UTF-8 with Keccak-256. The hash identifies a reference within one producer–buyer pair. It cannot prove that two differently spelled references represent different orders. The amount is set by the assigned buyer at step 2 and cannot be revised. No new amount can be supplied at approval. A commercial implementation would also need evidence of supplier agreement to the price.

Repeat steps 1–3 using a new reference and `false`. Both receipt and payable approval must revert. Check the batch via `getFood(id)`, and confirm that `getOrder(id)` still reports an unapproved order. A failed inspection is terminal. A successful receipt alone is insufficient to issue a payable until step 5. Repeating step 5 must revert.

The registry checks for an order with a read-only call to `Settlement.hasOrder`. Settlement reads the registered batch, role and receipt status from FoodTrace. Historical events identify the signing addresses. Real-world food quality, physical delivery and legal entitlement still require independent evidence. The contracts trust the administrator to verify the organizations behind those addresses.
