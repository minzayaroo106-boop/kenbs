from datetime import datetime
import hashlib
import os
import certifi
from dotenv import load_dotenv
from PIL import Image
from pymongo import ASCENDING, DESCENDING, MongoClient, ReturnDocument

load_dotenv()

MONGO_URI = os.getenv("MONGO_URI", "")
MONGO_DB_NAME = os.getenv("MONGO_DB_NAME", "kenbs1_bot")

if not MONGO_URI:
  raise ValueError(
      "MONGO_URI မထည့်ရသေးပါ။ .env သို့မဟုတ် Render Environment Variables"
      " ထဲတွင် MONGO_URI ထည့်ပေးပါ။"
  )

client = MongoClient(MONGO_URI, tlsCAFile=certifi.where())
db = client[MONGO_DB_NAME]

settings_col = db["settings"]
packages_col = db["packages"]
payments_col = db["payment_accounts"]
slips_col = db["slips"]
posters_col = db["posters"]
counters_col = db["counters"]


def get_next_id(counter_name: str) -> int:
  doc = counters_col.find_one_and_update(
      {"_id": counter_name},
      {"$inc": {"seq": 1}},
      upsert=True,
      return_document=ReturnDocument.AFTER,
  )
  return int(doc["seq"])


def init_db():
  # Indexes
  slips_col.create_index("sha256_hash")
  slips_col.create_index("user_id")
  posters_col.create_index([("id", DESCENDING)])

  # Default Settings (ရှိပြီးသားဆိုလျှင် အဟောင်းကို မဖျက်ဘဲ ချန်ထားမည်)
  defaults = [
      ("bot_active", "1"),
      ("special_movie_price", "2000"),
  ]
  for k, v in defaults:
    settings_col.update_one(
        {"_id": k},
        {"$setOnInsert": {"value": v}},
        upsert=True,
    )

  # Default Packages
  default_packages = [
      {
          "_id": "1m",
          "code": "1m",
          "name": "🎥 1 Movie",
          "category": "member",
          "price": 1000,
          "invite_link": "https://t.me/+Your1MovieLink",
          "is_active": 1,
          "order": 1,
      },
      {
          "_id": "10m",
          "code": "10m",
          "name": "🎥 10 Movies",
          "category": "member",
          "price": 5000,
          "invite_link": "https://t.me/+Your10MoviesLink",
          "is_active": 1,
          "order": 2,
      },
      {
          "_id": "20m",
          "code": "20m",
          "name": "🎥 20 Movies",
          "category": "member",
          "price": 6000,
          "invite_link": "https://t.me/+Your20MoviesLink",
          "is_active": 1,
          "order": 3,
      },
      {
          "_id": "30m",
          "code": "30m",
          "name": "🎥 30 Movies",
          "category": "member",
          "price": 8000,
          "invite_link": "https://t.me/+Your30MoviesLink",
          "is_active": 1,
          "order": 4,
      },
      {
          "_id": "up_20",
          "code": "up_20",
          "name": "⚡ 10 မှ 20 Movies တိုး (+10 ကား)",
          "category": "upgrade",
          "price": 2000,
          "invite_link": "https://t.me/+Your20MoviesLink",
          "is_active": 1,
          "order": 5,
      },
      {
          "_id": "up_30",
          "code": "up_30",
          "name": "⚡ 10 မှ 30 Movies တိုး (+20 ကား)",
          "category": "upgrade",
          "price": 4000,
          "invite_link": "https://t.me/+Your30MoviesLink",
          "is_active": 1,
          "order": 6,
      },
  ]
  for pkg in default_packages:
    packages_col.update_one(
        {"_id": pkg["_id"]},
        {"$setOnInsert": pkg},
        upsert=True,
    )

  # Default Payment Account (ပထမဆုံးအကြိမ်သာ ထည့်မည်)
  if payments_col.count_documents({}) == 0:
    add_payment_account("KPay", "09764199664", "Min Zayar Oo")


# --- Settings Helpers ---
def get_setting(key: str, default: str = "") -> str:
  doc = settings_col.find_one({"_id": key})
  return str(doc["value"]) if doc and "value" in doc else default


def set_setting(key: str, value: str):
  settings_col.update_one(
      {"_id": key},
      {"$set": {"value": str(value)}},
      upsert=True,
  )


# --- Package Helpers ---
def get_all_packages():
  return list(packages_col.find({}, {"_id": 0}).sort("order", ASCENDING))


def get_package(code: str):
  return packages_col.find_one({"_id": code}, {"_id": 0})


def update_package_price(code: str, price: int):
  packages_col.update_one({"_id": code}, {"$set": {"price": int(price)}})


def update_package_link(code: str, link: str):
  packages_col.update_one({"_id": code}, {"$set": {"invite_link": link}})


def toggle_package_active(code: str) -> int:
  pkg = packages_col.find_one({"_id": code})
  if not pkg:
    return 0
  new_val = 0 if pkg.get("is_active", 1) == 1 else 1
  packages_col.update_one({"_id": code}, {"$set": {"is_active": new_val}})
  return new_val


# --- Payment Account Helpers ---
def get_payment_accounts():
  return list(payments_col.find({}, {"_id": 0}).sort("id", ASCENDING))


def add_payment_account(method: str, number: str, name: str):
  acc_id = get_next_id("payment_accounts")
  payments_col.insert_one({
      "id": acc_id,
      "method": method,
      "account_number": number,
      "account_name": name,
  })


def delete_payment_account(acc_id: int):
  payments_col.delete_one({"id": int(acc_id)})


# --- Image Hash & Slip Helpers ---
def compute_image_hashes(image_path: str):
  with open(image_path, "rb") as f:
    sha256_hash = hashlib.sha256(f.read()).hexdigest()

  # Perceptual dHash (ပုံတူ/Crop အနည်းငယ်လုပ်ထားသော ပြေစာဟောင်းများကို ဖမ်းယူရန်)
  img = (
      Image.open(image_path).convert("L").resize((9, 8), Image.Resampling.LANCZOS)
  )
  pixels = list(img.getdata())
  diff = []
  for row in range(8):
    for col in range(8):
      left = pixels[row * 9 + col]
      right = pixels[row * 9 + col + 1]
      diff.append("1" if left > right else "0")
  dhash = hex(int("".join(diff), 2))[2:].rjust(16, "0")
  return sha256_hash, dhash


def hamming_distance(h1: str, h2: str) -> int:
  return bin(int(h1, 16) ^ int(h2, 16)).count("1")


def check_duplicate_slip(sha256_hash: str, dhash: str):
  exact = slips_col.find_one({"sha256_hash": sha256_hash}, {"_id": 0})
  if exact:
    return exact

  for doc in slips_col.find({}, {"_id": 0}).sort("id", DESCENDING):
    stored_dhash = doc.get("dhash")
    if stored_dhash and hamming_distance(stored_dhash, dhash) <= 4:
      return doc
  return None


def create_slip(
    user_id: int,
    user_name: str,
    username: str,
    package_code: str,
    package_name: str,
    amount: int,
    sha256_hash: str,
    dhash: str,
    tg_file_id: str = "",
) -> int:
  slip_id = get_next_id("slips")
  now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
  slips_col.insert_one({
      "id": slip_id,
      "user_id": int(user_id),
      "user_name": user_name,
      "username": username,
      "package_code": package_code,
      "package_name": package_name,
      "amount": int(amount),
      "tg_file_id": tg_file_id,
      "sha256_hash": sha256_hash,
      "dhash": dhash,
      "status": "pending",
      "created_at": now,
  })
  return slip_id


def update_slip_file_id(slip_id: int, tg_file_id: str):
  slips_col.update_one(
      {"id": int(slip_id)},
      {"$set": {"tg_file_id": tg_file_id}},
  )


def get_slip(slip_id: int):
  return slips_col.find_one({"id": int(slip_id)}, {"_id": 0})


def update_slip_status(slip_id: int, status: str):
  slips_col.update_one({"id": int(slip_id)}, {"$set": {"status": status}})


def has_approved_order(user_id: int) -> bool:
  return (
      slips_col.count_documents(
          {"user_id": int(user_id), "status": "approved"}, limit=1
      )
      > 0
  )


# --- Poster Helpers (Telegram file_id သီးသန့် သိမ်းဆည်းမည်) ---
def add_poster(title: str, file_id: str) -> int:
  pid = get_next_id("posters")
  now = datetime.now().strftime("%Y-%m-%d %H:%M")
  posters_col.insert_one({
      "id": pid,
      "title": title,
      "file_id": file_id,
      "created_at": now,
  })
  return pid


def get_all_posters():
  return list(posters_col.find({}, {"_id": 0}).sort("id", DESCENDING))


def delete_poster(poster_id: int):
  posters_col.delete_one({"id": int(poster_id)})
