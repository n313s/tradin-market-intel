import hashlib
import re

from tradin_intel.donations import DONATION_WALLETS


BASE58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _b58decode(value: str) -> bytes:
    number = 0
    for char in value:
        if char not in BASE58_ALPHABET:
            raise ValueError(f"Invalid Base58 character: {char}")
        number = number * 58 + BASE58_ALPHABET.index(char)
    decoded = number.to_bytes((number.bit_length() + 7) // 8, "big") if number else b""
    leading_zeroes = len(value) - len(value.lstrip("1"))
    return b"\x00" * leading_zeroes + decoded


def _wallet(title: str) -> dict:
    return next(item for item in DONATION_WALLETS if item["title"] == title)


def test_bitcoin_wallet_is_valid_mainnet_p2pkh_base58check():
    address = _wallet("Bitcoin (BTC)")["address"]
    decoded = _b58decode(address)
    payload, checksum = decoded[:-4], decoded[-4:]
    expected = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]

    assert len(decoded) == 25
    assert payload[0] == 0x00
    assert checksum == expected


def test_ethereum_and_bnb_wallets_are_valid_matching_evm_addresses():
    ethereum = _wallet("USDT · Ethereum")["address"]
    bnb = _wallet("USDT · BNB Smart Chain")["address"]

    assert re.fullmatch(r"0x[0-9a-fA-F]{40}", ethereum)
    assert re.fullmatch(r"0x[0-9a-fA-F]{40}", bnb)
    assert ethereum == bnb


def test_solana_recipient_decodes_to_32_byte_public_key():
    address = _wallet("USDT · Solana")["address"]
    assert len(_b58decode(address)) == 32


def test_all_donation_networks_are_explicit_and_distinct():
    assert len(DONATION_WALLETS) == 4
    assert len({item["network"] for item in DONATION_WALLETS}) == 4
    assert all(item["asset"] and item["network"] and item["address"] for item in DONATION_WALLETS)
