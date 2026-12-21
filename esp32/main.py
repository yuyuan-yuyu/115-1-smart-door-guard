import network#wifi控制模組
import time#時間計時器模組
import ujson#MicroPython輕量json格式轉換器
import dht#溫濕度感測器模組
from machine import Pin,SoftI2C,ADC,PWM#硬體控制模組與腳位、I2C、類比、馬達PWM
from umqtt.simple import MQTTClient#Mqtt輕量化通訊套件

try:
  from wifi_config import wifi_ID,wifi_pass,MQTT_server#從外部設定檔讀取避免密碼寫死
except ImportError:
  wifi_ID="Eps32test"
  wifi_pass="12345678"
  MQTT_server="172.20.10.8"
  print("找不到wifi_config.py，請先複製wifi_config.example.py填入帳密")
client_ID=b"esp32_door_lock"#系統名稱，前面加b代表bytes格式
CONFIG_FILE="config.json"#用來把修改過的密碼存進ESP32記憶體的檔名

led_green=Pin(12,Pin.OUT)#腳位12並且是往外傳遞訊號
led_red=Pin(14,Pin.OUT)#腳位14並且是往外傳遞訊號
voice_pin=Pin(23,Pin.OUT)#聲音訊號往外輸出觸發語音模組
buzzer=Pin(27,Pin.OUT)#蜂鳴器訊號往外輸出
voice_pin.value(0)#強制設定為0低電位保證語音模組不會誤觸發
servo=PWM(Pin(4),freq=50)#伺服馬達黃線接GPIO4，頻率固定50Hz
SERVO_LOCK=26#馬達0度對應的上鎖數值(如果方向相反就跟SERVO_OPEN對調)
SERVO_OPEN=77#馬達90度對應的開鎖數值
servo.duty(SERVO_LOCK)#開機先把門鎖轉回上鎖位置

#感測器接受外界環境內容，回傳入ESP32獲得資料為(IN)
vib_pin=Pin(18,Pin.IN)#震動器訊息傳入
pir_pin=Pin(5,Pin.IN)#紅外線傳入訊息
btn_pins=[26,25,33,32]#四顆按鈕的訊號腳位
buttons=[]#先建立空串列用來裝四顆按鈕物件
for p in btn_pins:
  buttons.append(Pin(p,Pin.IN,Pin.PULL_UP))#依序把腳位設成上拉輸入放進buttons

dht_sensor=dht.DHT11(Pin(19))#腳位19並且利用DHT11模組判斷IN/OUT
mq2_adc=ADC(Pin(35))#MQ-2硬體是連續電壓，用類比轉數位轉成電腦可辨識的數位資料
mq2_adc.atten(ADC.ATTN_11DB)#將測量上限上調到3.3伏
GAS_THRESHOLD=2500#瓦斯煙霧觸發警報的門檻數值

i2c=SoftI2C(scl=Pin(22),sda=Pin(21),freq=100000)#通訊腳位建立，通訊速度設為100000Hz
addrs=i2c.scan()#掃描裝置位址並回傳串列
if len(addrs)>0:
  lcd_addr=addrs[0]#掃描到裝置時取第一個位址作為螢幕位址
else:
  lcd_addr=None#如果沒有接螢幕就設成None避免後面報錯
lcd_bl=0x08#LCD背光控制數值

def lcd_pulse(data):#送出Enable脈衝讓螢幕把資料讀進去
  i2c.writeto(lcd_addr,bytes([data|0x04]))#先把EN腳拉高
  time.sleep_us(500)
  i2c.writeto(lcd_addr,bytes([data&~0x04]))#再把EN腳拉低完成一次傳送
  time.sleep_us(100)

def lcd_write(val,mode):#把8位元資料拆成高4位和低4位分兩次送給螢幕
  hi=mode|(val&0xF0)|lcd_bl#取出高4位並保留背光
  lo=mode|((val<<4)&0xF0)|lcd_bl#把低4位左移補上並保留背光
  i2c.writeto(lcd_addr,bytes([hi]))
  lcd_pulse(hi)
  i2c.writeto(lcd_addr,bytes([lo]))
  lcd_pulse(lo)

def lcd_clear():#清除螢幕原本的文字
  lcd_write(0x01,0)
  time.sleep_ms(3)

def lcd_init():#開機初始化LCD1602的基本顯示設定
  for cmd in (0x33,0x32,0x28,0x0C,0x06,0x01):
    lcd_write(cmd,0)
    time.sleep_ms(5)

def lcd_show(line1,line2=""):#在螢幕第一行和第二行顯示文字
  lcd_clear()
  lcd_write(0x80,0)#游標移到第一行開頭
  for ch in (line1+" "*16)[:16]:#補滿16個空白避免舊字殘留
    lcd_write(ord(ch),1)
  lcd_write(0xC0,0)#游標移到第二行開頭
  for ch in (line2+" "*16)[:16]:
    lcd_write(ord(ch),1)

if lcd_addr!=None:
  lcd_init()
  lcd_show("System Booting..","Checking Net..")#連上螢幕時先顯示開機文字

def load_config():
  """從 config.json 讀取密碼與瓦斯門檻，失敗則回傳預設值。"""
  try:
    f=open(CONFIG_FILE,"r")
    data=ujson.loads(f.read())
    f.close()
    saved_pin=data.get("pin","1234")
    saved_gas=int(data.get("gas_th",2500))
    if len(saved_pin)!=4:
      saved_pin="1234"
    return saved_pin,saved_gas
  except:
    return "1234",2500

def save_config(new_pin,new_gas_th):
  """把修改後的密碼與瓦斯門檻寫進 config.json，斷電重開也會保留。"""
  try:
    f=open(CONFIG_FILE,"w")
    f.write(ujson.dumps({"pin":new_pin,"gas_th":new_gas_th}))
    f.close()
    print("設定已存進config.json:",new_pin,new_gas_th)
  except:
    print("設定存檔失敗")

boot_ms=time.ticks_ms()#記錄開機時間給後面MQ-2預熱20秒計算
correct_pin,GAS_THRESHOLD=load_config()#開機先讀出記憶中的密碼與瓦斯門檻
input_pin=''#記錄目前使用者按下的輸入密碼
door_open=False#記錄門目前是否有開
auto_lock_enabled=True#記錄門開後要不要5秒自動鎖回去
open_since_ms=0#記錄門打開當下的毫秒數
vib_enabled=True#震動警報開關狀態
wrong_count=0#記錄連續按錯幾次密碼
locked_out=False#記錄是不是在錯3次鎖定懲罰時間內
lockout_since_ms=0#記錄開始鎖定的毫秒數
last_pir_ms=0#記錄上次PIR紅外線觸發的時間
last_env_ms=0#記錄上次回報溫度和濕度的時間
last_gas_alarm_ms=0#記錄上次發送瓦斯警報的時間
last_activity_ms=time.ticks_ms()#記錄最後有人按按鈕或刷臉的時間
last_vib_ms=time.ticks_ms()#記錄上次計算震動平均的時間
last_reconnect_ms=0#記錄上次背景嘗試重連網路的時間
last_temp=25#暫存溫度數值
last_hum=60#暫存濕度數值
vib_samples=[]#空串列，用來收集三秒內的震動讀數
offline_queue=[]#斷網時用來暫存紀錄的串列，最多留20筆
MAX_QUEUE=20#離線暫存上限，避免記憶體被塞爆
wlan=network.WLAN(network.STA_IF)#設定ESP32為連網客戶端模式
client=None#MQTT連線物件，沒連上時為None
mqtt_ok=False#記錄目前MQTT有沒有成功連上

def beep(ms=80):#預設響80毫秒，有傳數字就照傳的毫秒數響
  buzzer.value(1)#電位以1跟0表示高低電位產生電位差通電
  time.sleep_ms(ms)#維持ms毫秒，預設ms=80
  buzzer.value(0)#斷電停止發聲

def play_welcome_voice():#送出短脈衝觸發ISD1820播放歡迎語音
  voice_pin.value(1)#拉高觸發語音播放
  time.sleep_ms(50)
  voice_pin.value(0)#拉低斷電

def send_or_queue(topic,msg_str,keep_offline=True):#有網路就直接發，沒網路就先存進離線串列
  global mqtt_ok
  if mqtt_ok and client!=None and wlan.isconnected():
    try:
      client.publish(topic,msg_str.encode("utf-8"))
      return
    except:
      mqtt_ok=False
  if keep_offline:
    offline_queue.append((topic,msg_str))#存進串列等網路恢復再補傳
    if len(offline_queue)>MAX_QUEUE:
      offline_queue.pop(0)#超過20筆就把最舊的第一筆丟掉

def flush_offline_queue():#網路恢復後把離線暫存的紀錄依序補傳回去
  global mqtt_ok
  while len(offline_queue)>0 and mqtt_ok and client!=None:
    item=offline_queue[0]#先看最舊的那一筆
    try:
      client.publish(item[0],item[1].encode("utf-8"))
      offline_queue.pop(0)#確定送出成功才從串列移掉
    except:
      mqtt_ok=False
      break

def set_locked_state():#執行此行global為干涉外圍變數數值的宣告
  global door_open,input_pin,last_activity_ms,auto_lock_enabled
  door_open=False#標記門已關上
  auto_lock_enabled=True#恢復下次開門會自動上鎖
  input_pin=''#清空按到一半的密碼
  last_activity_ms=time.ticks_ms()#重新計算待機時間
  servo.duty(SERVO_LOCK)#馬達轉回0度表示實體上鎖
  led_green.value(0)#關綠燈
  led_red.value(1)#亮紅燈表示上鎖
  if lcd_addr!=None:
    lcd_show("Door:LOCKED","Enter PIN")

def unlock_door(auto_lock=True):#開門函式，預設開門後會自動上鎖
  global door_open,wrong_count,input_pin,last_activity_ms,open_since_ms,auto_lock_enabled
  if door_open:#如果門本來就開著就直接結束不再重複動作
    return
  door_open=True#標記門已開啟
  auto_lock_enabled=auto_lock#決定這次開門要不要自動鎖回去
  open_since_ms=time.ticks_ms()#記下開門時間給主迴圈倒數5秒
  wrong_count=0#開門成功就把錯誤次數歸零
  input_pin=''#清空輸入密碼
  last_activity_ms=time.ticks_ms()#更新最後操作時間
  servo.duty(SERVO_OPEN)#馬達轉到90度表示實體開鎖
  led_red.value(0)#關紅燈
  led_green.value(1)#亮綠燈表示開門
  play_welcome_voice()#播放歡迎語音
  beep(150)#蜂鳴器響150毫秒提醒
  if lcd_addr!=None:
    lcd_show("Door:OPEN","Welcome Home")
  print("門已開啟(自動上鎖:",auto_lock,")")

def mqtt_callback(topic,msg):
  """處理從 Node-RED 或電腦端收到的雙向控制指令。"""
  global vib_enabled,correct_pin,last_activity_ms,GAS_THRESHOLD
  cmd=msg.decode("utf-8").strip()#把收到的bytes轉成文字並去掉空白
  print("收到指令:",cmd)
  if cmd=="OPEN":
    unlock_door(auto_lock=True)
  elif cmd=="LOCK":
    beep(100)
    set_locked_state()
  elif cmd=="FACE":
    last_activity_ms=time.ticks_ms()
    if door_open==False and lcd_addr!=None:
      lcd_show("Face Detected!","Enter PIN/Wait")
  elif cmd=="VIB_ON":
    vib_enabled=True
  elif cmd=="VIB_OFF":
    vib_enabled=False
  elif cmd.startswith("PIN:") and len(cmd)==8:#確認是PIN:開頭且總長8碼
    correct_pin=cmd[4:]#切掉前4碼把後面新密碼存起來
    save_config(correct_pin,GAS_THRESHOLD)#同步寫進config.json斷電也不會忘記
  elif cmd.startswith("GAS_TH:"):
    try:
      val=int(cmd[7:])
      if 500<=val<=4095:
        GAS_THRESHOLD=val
        save_config(correct_pin,GAS_THRESHOLD)
        print("瓦斯門檻已更新為:",GAS_THRESHOLD)
    except:
      print("瓦斯門檻格式錯誤")

def try_connect_network(timeout_sec=5):#開機時最多等5秒，連不上就直接進離線模式不卡死
  global client,mqtt_ok
  wlan.active(False)#先關閉再重開避免軟重啟卡住
  time.sleep(0.5)
  wlan.active(True)
  time.sleep(0.5)
  if wlan.isconnected()==False:
    print("嘗試連線Wi-Fi(最多等",timeout_sec,"秒)...")
    wlan.connect(wifi_ID,wifi_pass)
    start_ms=time.ticks_ms()
    while wlan.isconnected()==False and time.ticks_diff(time.ticks_ms(),start_ms)<timeout_sec*1000:
      time.sleep_ms(200)
  if wlan.isconnected():
    print("網路已連上:",wlan.ifconfig()[0])
    try:
      c=MQTTClient(client_ID,MQTT_server,port=1883,keepalive=30)
      c.set_callback(mqtt_callback)#設定收到訊息時呼叫mqtt_callback
      c.set_last_will(b"door/status",b"OFFLINE",retain=True,qos=1)#斷線時Broker自動發離線通知
      c.connect()
      c.publish(b"door/status",b"ONLINE",retain=True,qos=1)#連上線立刻發在線狀態
      c.subscribe(b"door/cmd")#訂閱door/cmd這個主題
      client=c
      mqtt_ok=True
      print("MQTT已連上!")
      flush_offline_queue()#連上線馬上把離線紀錄補傳回去
    except:
      mqtt_ok=False
      print("MQTT連線失敗，先以離線模式運作")
  else:
    mqtt_ok=False
    print("目前無Wi-Fi，進入離線保底模式")

def background_reconnect():#斷線後每15秒在背景悄悄重試連線
  global last_reconnect_ms
  now_ms=time.ticks_ms()
  if time.ticks_diff(now_ms,last_reconnect_ms)<15000:
    return
  last_reconnect_ms=now_ms
  if wlan.isconnected()==False or mqtt_ok==False:
    print("背景嘗試重連網路...")
    try_connect_network(timeout_sec=2)

try_connect_network(timeout_sec=5)#開機先試連5秒，連不上照常開門鎖
set_locked_state()#開機初始化成紅燈上鎖狀態

while True:#主迴圈會一直重複檢查以下所有功能
  if wlan.isconnected() and mqtt_ok and client!=None:
    try:
      client.check_msg()#檢查有沒有收到MQTT的新指令
    except:
      mqtt_ok=False
  else:
    background_reconnect()#沒網路就每15秒自動試著重連

  now_ms=time.ticks_ms()#取得目前的毫秒數

  #1.開門滿5秒就自動上鎖
  if door_open and auto_lock_enabled and time.ticks_diff(now_ms,open_since_ms)>=5000:
    print("5秒到，自動上鎖！")
    set_locked_state()

  #2.密碼連續錯誤3次鎖定10秒檢查
  if locked_out:
    if time.ticks_diff(now_ms,lockout_since_ms)>=10000:
      locked_out=False
      wrong_count=0
      set_locked_state()
    else:
      time.sleep_ms(100)
      continue#鎖定期間直接跳回迴圈開頭不掃描下面按鈕

  #3.掃描4顆按鈕輸入密碼(1到4)
  if door_open==False:
    for i in range(len(buttons)):
      btn=buttons[i]
      if btn.value()==0:#上拉輸入按下去會變成0
        last_activity_ms=now_ms
        beep(60)
        digit=str(i+1)#第0顆按鈕代表數字1以此類推
        input_pin=input_pin+digit
        print("輸入:","*"*len(input_pin))
        if lcd_addr!=None:
          lcd_show("Door:LOCKED","Enter PIN:"+"*"*len(input_pin))
        while btn.value()==0:#等手指放開避免重複讀取
          time.sleep_ms(20)
        time.sleep_ms(80)

        if len(input_pin)==4:#輸入滿4碼開始比對密碼
          send_or_queue(b"door/pin",input_pin,keep_offline=True)#有網直傳，斷網就暫存補傳
          if input_pin==correct_pin:
            unlock_door(auto_lock=True)
          else:
            wrong_count=wrong_count+1#錯誤次數加1
            beep(300)
            if wrong_count>=3:#錯滿3次鎖定10秒
              locked_out=True
              lockout_since_ms=time.ticks_ms()
              if lcd_addr!=None:
                lcd_show("LOCKED OUT! 10s","Too many tries")
              send_or_queue(b"door/alarm","⚠️ 密碼連續錯誤3次！系統鎖定10秒",keep_offline=True)
            else:
              if lcd_addr!=None:
                lcd_show("ERROR! Wrong PIN","Try again...")
              time.sleep(1.5)
              set_locked_state()
          input_pin=''#比對完就把輸入密碼清空

  #4.SW-420震動感測每3秒算一次平均
  if vib_enabled:
    vib_samples.append(vib_pin.value())#把當下讀值存進串列
    if time.ticks_diff(now_ms,last_vib_ms)>=3000:
      last_vib_ms=now_ms
      if len(vib_samples)>0:
        avg_vib=sum(vib_samples)/len(vib_samples)#算出3秒內的平均值
      else:
        avg_vib=0
      vib_samples=[]#算完清空串列重新收集
      if avg_vib>0:
        print("⚠️ 偵測到異常震動!")
        last_activity_ms=now_ms
        if lcd_addr!=None and door_open==False:
          lcd_show("ALARM! Tamper!","Vibration Alert")
        beep(400)
        send_or_queue(b"door/alarm","⚠️ 警告：門鎖遭受異常震動！",keep_offline=True)
        if door_open==False:
          time.sleep(1.5)
          set_locked_state()
      else:
        send_or_queue(b"door/alarm","正常",keep_offline=False)#正常狀態不用離線暫存

  #5.HC-SR501人體接近感測(冷卻15秒避免一直發通知)
  if door_open==False and pir_pin.value()==1 and time.ticks_diff(now_ms,last_pir_ms)>=15000:
    last_pir_ms=now_ms
    print("⚠️ 有人靠近門口!")
    send_or_queue(b"door/alarm","⚠️ 有人靠近門口",keep_offline=True)

  #6.MQ-2煙霧瓦斯與DHT11溫濕度每5秒讀取回報
  if time.ticks_diff(now_ms,last_env_ms)>=5000:
    last_env_ms=now_ms
    try:
      dht_sensor.measure()#讀取一次溫濕度感測器
      last_temp=dht_sensor.temperature()
      last_hum=dht_sensor.humidity()
    except OSError:
      print("DHT11讀取逾時，沿用上一筆數值")

    gas_val=mq2_adc.read()#讀取MQ-2類比數值(0到4095)
    env_msg=ujson.dumps({"temp":last_temp,"hum":last_hum,"gas":gas_val})#打包成json文字
    print("環境數值:",env_msg)
    send_or_queue(b"door/env",env_msg,keep_offline=False)#環境數值只即時傳不塞爆離線串列

    #無人操作超過10秒且門鎖著就讓螢幕顯示環境數值
    if door_open==False and time.ticks_diff(now_ms,last_activity_ms)>=10000:
      if len(input_pin)>0:
        input_pin=''
      if lcd_addr!=None:
        if mqtt_ok:
          net_tag="ON"
        else:
          net_tag="OFF"
        lcd_show("T:"+str(last_temp)+"C H:"+str(last_hum)+"% "+net_tag,"Gas:"+str(gas_val)+" LOCKED")

    #開機滿20秒讓MQ-2預熱完後，煙霧超標或高溫火災就自動開門逃生
    if time.ticks_diff(now_ms,boot_ms)>=20000:
      if (gas_val>GAS_THRESHOLD or last_temp>=50) and time.ticks_diff(now_ms,last_gas_alarm_ms)>=10000:
        last_gas_alarm_ms=now_ms
        print("🔥 緊急警報：偵測到煙霧/瓦斯或高溫，自動開門！")
        unlock_door(auto_lock=False)#傳入False讓門保持開啟逃生
        if lcd_addr!=None:
          lcd_show("DANGER! GAS/FIRE","Door UNLOCKED!")
        for i in range(3):
          beep(200)
          time.sleep_ms(100)
        send_or_queue(b"door/alarm","🔥 緊急警報：偵測到煙霧/高溫，門鎖已自動開啟逃生！",keep_offline=True)

  time.sleep_ms(30)#每次迴圈稍微停30毫秒讓系統更穩定
