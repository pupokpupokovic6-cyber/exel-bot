"""Isolated test. Requires pgserver and an unused temporary database directory."""
import asyncio
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
from datetime import timedelta
import pgserver

os.environ.update(DATABASE_URL="unused", CHANNEL_ID="1", ADMINS="77",
                  USDT_BEP_ADDRESS="0x"+"ab"*20, BOT_TOKEN="123:TEST")
import bot as b


class Telegram:
    def __init__(self):
        self.sent = []
        self.failure = True

    async def send_document(self, uid, file, **kwargs):
        if self.failure and file == "file1":
            self.failure = False
            raise TimeoutError
        self.sent.append(file)

    async def send_message(self, uid, text, **kwargs):
        self.sent.append(text)

    async def reply_text(self, text, **kwargs):
        self.sent.append(text)


def get(oid):
    with b.conn() as c:
        return b.read_order(c, oid)


async def run():
    b.init()
    b.payment_init()
    b.payment_init()
    fake = Telegram()
    names = b.CATALOG[:2]
    with b.conn() as c:
        for uid in range(1,7):
            c.execute("INSERT INTO users(user_id,lang,cart,ref_by) VALUES(%s,'ru',%s,99)",
                      (uid, b.json.dumps(names)))
        for index,name in enumerate(names):
            c.execute("INSERT INTO materials VALUES(%s,'ru',%s,'guide',1)", (name,"file"+str(index)))

    async def submit(uid, tx, plan="month"):
        oid, price = b.quote_order(b.get_user(uid), plan, None, "ru")
        await b.network(SimpleNamespace(message=fake), uid, oid, "BEP20")
        b.receive(uid, oid, tx)
        return oid

    oid = await submit(1,"a"*64,"batch")
    order = get(oid)
    assert order["status"] == "checking"
    chain = b.chain
    event = {"address":"0x"+chain.BSC_TOKEN, "topics":["0x"+chain.TRANSFER,"0"*64,"0"*24+"ab"*20],
             "data":hex(int(order["price"])*10**18)}
    assert chain.inspect_logs(order,[event],order["opened"])[0] == "verified"
    for change in ({"data":"0x1"}, {"address":"0"*40}, {"topics":[chain.TRANSFER,"0"*64,"0"*64]}):
        assert chain.inspect_logs(order,[dict(event, **change)],order["opened"])[0] == "review"
    assert chain.inspect_logs(order,[event],order["opened"]-timedelta(days=1))[0] == "review"

    async def check(row):
        return chain.inspect_logs(row,[event],row["opened"])

    tron = dict(order)
    tron.update(network="TRC20",wallet="TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t")
    assert chain.recipient("TRC20",tron["wallet"]) == chain.TRON_TOKEN
    trlog = dict(event,address=chain.TRON_TOKEN,topics=[chain.TRANSFER,"0"*64,chain.TRON_TOKEN.zfill(64)],
                 data=hex(int(order["price"])*10**6))
    assert chain.inspect_logs(tron,[trlog],order["opened"])[0] == "verified"
    assert chain.inspect_logs(tron,[trlog,trlog],order["opened"])[0] == "review"
    from unittest.mock import patch
    import httpx
    client = httpx.AsyncClient
    stamp = int(order["opened"].timestamp())+1
    btc = dict(order,network="BTC",wallet="bc1test")
    payload = {"txid":btc["txid"],"status":{"confirmed":True,"block_time":stamp},
               "vout":[{"value":15000,"scriptpubkey_address":"bc1test"}]}
    def response(request):
        return httpx.Response(200,json=payload)
    with patch.object(httpx,"AsyncClient",lambda **kw: client(transport=httpx.MockTransport(response))):
        assert "0.00015000 BTC" in (await chain.check(btc))[1]
        payload["status"]["confirmed"]=False
        assert await chain.check(btc) is None
        payload["status"]["confirmed"]=True
        payload["vout"]=[]
        assert (await chain.check(btc))[0]=="review"
    print("PASS BTC: confirmed, pending, wrong address")
    chain.check = check
    await b.verify(oid)
    assert get(oid)["status"] == "verified"
    assert not fake.sent.count("file0")
    b.approve(oid, 1, None)
    assert get(oid)["status"] == "verified"
    q = SimpleNamespace(message=SimpleNamespace(chat=SimpleNamespace(type="private"),
                                                  reply_text=fake.reply_text))
    await b.shop_button(q,SimpleNamespace(bot=fake),77,f"credit:{oid}")
    b.approve(oid,77,None)
    assert get(oid)["status"] == "paid"
    await b.deliver(fake, oid)
    assert fake.sent.count("file0")==1 and get(oid)["status"]=="paid"
    with b.conn() as c:
        c.execute("UPDATE checks SET retry_at=now() WHERE oid=%s",(oid,))
    await b.payments_job(SimpleNamespace(bot=fake))
    assert fake.sent.count("file0")==fake.sent.count("file1")==1
    assert get(oid)["status"]=="granted"
    repeat = await submit(2,"0x"+"A"*64)
    assert get(repeat)["status"]=="review"
    b.approve(repeat,77,b.token_for(get(repeat)))
    assert get(repeat)["status"]=="review"
    late = await submit(3,"b"*64)
    with b.conn() as c:
        c.execute("UPDATE checks SET submitted=now()-interval '31 minutes' WHERE oid=%s",(late,))
    await b.verify(late)
    assert get(late)["status"]=="review"
    b.approve(late,77,b.token_for(get(late)))
    b.approve(late,77,b.token_for(get(late)))
    await b.deliver(fake,late)
    assert get(late)["status"]=="granted"
    with b.conn() as c:
        assert c.execute("SELECT count(*) FROM codes").fetchone()[0]==1
        assert c.execute("SELECT count(*) FROM ref_earn").fetchone()[0]==2
    pending = await submit(4,"c"*64)
    async def unavailable(row):
        raise TimeoutError
    chain.check = unavailable
    await b.verify(pending)
    assert get(pending)["status"]=="checking"
    ctx = SimpleNamespace(bot=fake,args=[])
    u = SimpleNamespace(effective_user=SimpleNamespace(id=77),message=SimpleNamespace(
        text="/queue",reply_text=fake.reply_text))
    await b.shop_command(u,ctx)
    u.effective_user.id=4
    u.message.text="/orders"
    await b.shop_command(u,ctx)
    assert any(b.tr("ru","checking") in x for x in fake.sent)
    for lang in ("en","ru","es","zh"):
        assert all(b.tr(lang,key) for key in b.SHOP_COPY)
    await b.shop_button(q,ctx,77,f"deny:{repeat}")
    assert get(repeat)["status"]=="review"
    await b.shop_button(q,ctx,77,f"decline:{repeat}:{b.token_for(get(repeat))}")
    assert get(repeat)["status"]=="rejected"
    assert b.tr("ru","denied") in fake.sent[-1]
    assert not b.record_vote(2,oid,1)
    assert b.record_vote(1,oid,-1)
    assert not b.record_vote(1,oid,1)
    assert not b.record_vote(4,pending,1)
    assert b.stars_total(10)==800
    star_id,price=b.quote_order(b.get_user(4),"month",None,"ru")
    async def answer(**kwargs):
        assert kwargs["ok"] is False
    await b.precheck(SimpleNamespace(pre_checkout_query=SimpleNamespace(from_user=SimpleNamespace(id=4),answer=answer)),None)
    with b.conn() as c:
        c.execute("UPDATE checks SET stars=%s,network='XTR' WHERE oid=%s",(b.stars_total(price),star_id))
        c.execute("UPDATE orders SET status='stars' WHERE id=%s",(star_id,))
    bill=SimpleNamespace(invoice_payload=f"stars:{star_id}",currency="XTR",total_amount=b.stars_total(price),telegram_payment_charge_id="test-charge")
    assert not b.valid_bill(get(star_id),3,bill)
    assert b.book_stars(4,bill)=="receipt"
    assert b.book_stars(4,bill)=="duplicate"
    assert get(star_id)["status"]=="paid"
    await b.deliver(fake,star_id)
    assert get(star_id)["status"]=="granted"
    print("PASS Stars")
    print("PASS: one vote per delivered order")
    print("PASS: TRON, callbacks, queue, orders, RPC timeout")
    print("PASS: basket, amount, token, time, recipient, admin, retry, duplicate, timeout, referral and code")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        server = pgserver.get_server(Path(root))
        try:
            b.DATABASE_URL = server.get_uri()
            asyncio.run(run())
        finally:
            server.cleanup()


