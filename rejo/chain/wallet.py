"""Builds the unsigned deposit transaction (SOL or an SPL token to Aurora's deposit address) for the user's wallet to
sign and send. rejo never sees a private key: the wallet (Phantom) signs in the browser."""

from __future__ import annotations

import struct

import base58
import httpx
from solders.hash import Hash
from solders.instruction import AccountMeta, Instruction
from solders.message import Message
from solders.pubkey import Pubkey
from solders.system_program import ID as SYSTEM
from solders.system_program import TransferParams, transfer
from solders.transaction import Transaction

from rejo.config import settings

TOKEN = Pubkey.from_string("TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA")
TOKEN_2022 = Pubkey.from_string("TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb")
ATA = Pubkey.from_string("ATokenGPvbd2VEuDZbPx9ZwdCvwgWcVvT4mUj8BHA6vA")


class WalletError(RuntimeError):
    pass


async def _rpc(method: str, params: list) -> dict:
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(settings().solana_rpc_url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    body = r.json()
    if "error" in body:
        raise WalletError(f"Solana RPC {method}: {body['error'].get('message')}")
    return body["result"]


def ata(owner: Pubkey, mint: Pubkey, program: Pubkey = TOKEN) -> Pubkey:
    return Pubkey.find_program_address([bytes(owner), bytes(program), bytes(mint)], ATA)[0]


def spl_instructions(payer: Pubkey, dest_owner: Pubkey, mint: Pubkey, amount: int, decimals: int, program: Pubkey = TOKEN) -> list[Instruction]:
    src, dst = ata(payer, mint, program), ata(dest_owner, mint, program)
    create = Instruction(ATA, bytes([1]), [   # CreateIdempotent: the deposit address may not hold this token yet
        AccountMeta(payer, True, True), AccountMeta(dst, False, True), AccountMeta(dest_owner, False, False),
        AccountMeta(mint, False, False), AccountMeta(SYSTEM, False, False), AccountMeta(program, False, False)])
    send = Instruction(program, bytes([12]) + struct.pack("<QB", amount, decimals), [   # TransferChecked
        AccountMeta(src, False, True), AccountMeta(mint, False, False), AccountMeta(dst, False, True), AccountMeta(payer, True, False)])
    return [create, send]


async def deposit_tx(*, payer: str, deposit_address: str, amount: int, mint: str | None, decimals: int | None) -> str:
    """Base58 of the unsigned transaction (Phantom's signAndSendTransaction takes it as `message`)."""
    try:
        p, d = Pubkey.from_string(payer), Pubkey.from_string(deposit_address)
    except ValueError as exc:
        raise WalletError("Not a Solana address.") from exc
    if mint is None:
        ixs = [transfer(TransferParams(from_pubkey=p, to_pubkey=d, lamports=int(amount)))]
    else:
        info = await _rpc("getAccountInfo", [mint, {"encoding": "base64"}])
        owner = Pubkey.from_string(((info or {}).get("value") or {}).get("owner") or str(TOKEN))
        ixs = spl_instructions(p, d, Pubkey.from_string(mint), int(amount), int(decimals or 0), owner)
    bh = (await _rpc("getLatestBlockhash", [{"commitment": "finalized"}]))["value"]["blockhash"]
    tx = Transaction.new_unsigned(Message.new_with_blockhash(ixs, p, Hash.from_string(bh)))
    return base58.b58encode(bytes(tx)).decode()
