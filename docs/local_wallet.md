# Sign a local FoodTrace order with MetaMask

This exercise uses a disposable Anvil network on your own computer. The browser wallet signs the five business actions. Anvil's first public development account handles the initial deployment. Flask reads the resulting events. The hosted classroom demo and the Sepolia setup page are separate.

Use a dedicated test browser profile, synthetic data and empty test wallets. Anvil's [default development accounts](https://www.getfoundry.sh/anvil/index.html) are publicly known. Never use them for assets or on public networks. The setup script accepts public addresses only. Keep signing keys and recovery phrases out of the app, command line, repository and screenshots.

## 1. Start a private lab node

Use Python 3.10 or later, the project requirements, Anvil (tested with 1.7.1) and a browser with MetaMask. Run the commands from the FoodTrace project root. In the first PowerShell window, start Anvil and leave it running.

```powershell
anvil --host 127.0.0.1 --port 8545 --chain-id 31337 --quiet
```

Keep the default accounts and automatic mining. Use a new, unused port if 8545 is busy, and use the same port everywhere below. Keep the node on loopback and do not fork another chain.

In MetaMask, [add or select a custom network](https://support.metamask.com/configure/networks/how-to-add-a-custom-network-rpc/) named **FoodTrace Anvil**, with RPC URL `http://127.0.0.1:8545`, chain ID `31337` and currency symbol `ETH`. Leave the explorer URL empty. All balances on this lab chain are simulated.

## 2. Deploy and assign three distinct signers

In a second PowerShell window with the Python environment active, run `python -m pip install -r requirements.txt` if needed. Choose one setup method.

**Fresh MetaMask test accounts.** Create three disposable accounts in the test profile. Copy each public address into the corresponding prompt.

```powershell
$producer = Read-Host 'Producer public address'
$inspector = Read-Host 'Inspector public address'
$buyer = Read-Host 'Buyer public address'
python tools/setup_anvil.py --port 8545 --producer $producer --inspector $inspector --buyer $buyer --fund-roles
```

`--fund-roles` asks Anvil to set each zero-balance role address to one simulated ETH for gas. It leaves nonzero balances unchanged. No transfer occurs.

**Preconfigured development wallets.** If your isolated wallet profile already controls Anvil's default accounts 1, 2 and 3, use the shorter command. Account numbers start at 0. The script prints each address so you can verify the selection.

```powershell
python tools/setup_anvil.py --port 8545
```

The script checks the client, chain and development accounts before deployment. It deploys FoodTrace and Settlement, binds the pair and assigns producer, inspector and buyer. It verifies the six receipts, both contract links and all three roles.

## 3. Start the site

Copy the printed PowerShell lines from `$env:CHAIN_MODE='anvil'` through `python app.py` into that same second window. These lines include the local RPC URL, first deployment block, both contract addresses and an empty database URL. Keep any project `.env` free of remote database settings for this exercise. The local SQL index rebuilds from Anvil.

Open [the local site](http://127.0.0.1:5000) and verify **Anvil (local)**. The [configuration endpoint](http://127.0.0.1:5000/api/config) should show `anvil`, chain ID `31337` and the printed contract pair. The ledger starts empty. The `/deploy` page is reserved for Sepolia.

## 4. Verify one approval

Connect the three test accounts to the local site. In **Operations**, select the correct MetaMask account before each action. Click **Connect MetaMask** again after switching accounts. Check the network, account and target contract before confirming. Wait for each receipt before continuing.

| Signer | Action |
| --- | --- |
| Producer | Register Pear from Singapore with a past date, reference `LAB-001`, and the buyer and inspector addresses printed by setup. Save the batch ID. |
| Buyer | Record an order for S$500.00. |
| Inspector | Record a passing inspection with a short synthetic note. |
| Buyer | Confirm receipt. |
| Buyer | Approve the payable. |

Open **Trace a batch** using the saved ID. Expect five events, confirmed receipt and S$500 approved. No money moves. Repeat with a different reference and a failed inspection to see a blocked batch.

If the wallet shows the wrong role, compare its active address with the script output and reconnect. If Anvil restarts, stop Flask, rerun setup and use its newly printed settings. Each setup run deploys a fresh pair. Addresses and hashes can differ. The public classroom ledger starts separately with Strawberry at FT-001. Stop both local processes with Ctrl+C when finished.
