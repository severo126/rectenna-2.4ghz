// rectenna_bench.ino — the main Arduino sketch. It ties together the synthesizer (adf4351.ino)
// and the DC readings (detector.ino), and listens for commands from the laptop.
//
// HOW ARDUINO TABS WORK: every .ino file in this folder is glued into one program when you
// compile. So functions defined in adf4351.ino and detector.ino can be called from here.
// Open this folder in the Arduino IDE and you'll see three tabs.
//
// WHY A COMMAND PROTOCOL: you'll run hundreds of measurements (every power level, every load,
// every distance). Typing them by hand is slow and error-prone. Instead the laptop (file
// 03_sweep_logger.py) sends short text commands, and the Arduino replies with one line of
// numbers per measurement. That turns the Arduino into a simple lab instrument.
//
// Filled in by Claude at severo's request (2026-11-20).
//
// ---------------------------------------------------------------------------------------------
// STEP 1. Serial command protocol.
// ---------------------------------------------------------------------------------------------
// Commands (one per line, ending in a newline):
//   F <MHz>       set the frequency, e.g. "F 2400"
//   P <0..3>      set the output power step (0 = −4 dBm ... 3 = +5 dBm)
//   ON / OFF      turn the RF output on or off (OFF lets you measure the zero offset)
//   R <n>         read all four detector channels, averaging n samples each
//   L             report whether the synthesizer is phase-locked
//   ?             print a help line
// Every reply should be ONE line, comma separated, starting with a word that says what it is,
//   e.g.  "DATA,<ms>,<a0 mV>,<a1 mV>,<a2 mV>,<a3 mV>"  or  "OK,F,2400"  or  "ERR,<reason>".
// WHY: one line per reply makes the Python side trivial and makes errors impossible to miss.
//
// Replies as built (03_sweep_logger.py parses DATA as exactly 6 fields):
//   F 2437      -> OK,F,2437.000          P 3   -> OK,P,3
//   ON          -> OK,ON                  OFF   -> OK,OFF
//   R 16        -> DATA,48213,7.41,2.10,3.02,1.63
//   L           -> OK,L,1   (1 = locked, 0 = not)
//   ?           -> OK,HELP,F <MHz>|P <0-3>|ON|OFF|R <n>|L|?
//   errors      -> ERR,NOLOCK  ERR,RANGE  ERR,UNKNOWN  ERR,TOOLONG

#include <SPI.h>

// ---------------------------------------------------------------------------------------------
// STEP 2. Global settings.
// ---------------------------------------------------------------------------------------------
// Pins (README wiring). SCK = D13 and MOSI = D11 are fixed by the Uno's hardware SPI.
const uint8_t PIN_LE = 10;               // ADF4351 LE (latch enable), via the level shifter
const uint8_t PIN_LD = 2;                // ADF4351 MUXOUT / LD (lock detect), via the level shifter
const uint8_t PIN_DET[4] = {A0, A1, A2, A3};   // the four detector DC outputs

const long BAUD = 115200;                // must match BAUD in config.py

// What the synthesizer is set to right now, so the registers can be re-sent when one changes.
float   freqMHz   = 2400.0;
uint8_t powerStep = 0;                   // 0..3 = -4, -1, +2, +5 dBm
bool    rfOn      = false;

const unsigned long LOCK_TIMEOUT_MS = 50;   // datasheet lock time is well under 1 ms at 25 MHz PFD
const uint16_t MAX_AVG = 1024;              // 1024 x 1023 counts still fits a 32-bit sum

// ---------------------------------------------------------------------------------------------
// STEP 3. setup()
// ---------------------------------------------------------------------------------------------
void setup() {
  Serial.begin(BAUD);
  adfBegin();                            // SPI + LE/LD pins (adf4351.ino)
  detectorBegin();                       // 1.1 V reference + settle (detector.ino)

  // Safe default: 2400 MHz, the LOWEST power step, output OFF.
  // WHY start off and low: you can check the circuit is sane before any RF is radiated.
  adfProgram(freqMHz, powerStep, rfOn);
  if (!adfWaitForLock(LOCK_TIMEOUT_MS)) {
    Serial.println("BOOT,NOLOCK");       // boot text; the laptop ignores everything before READY
  }
  Serial.println("READY");
}

// ---------------------------------------------------------------------------------------------
// STEP 4. loop()
// ---------------------------------------------------------------------------------------------
// Characters collect in a buffer until '\n'. Serial.read() never waits, so loop() never blocks.
char    lineBuf[32];
uint8_t lineLen = 0;
bool    lineTooLong = false;

void loop() {
  while (Serial.available() > 0) {
    char ch = Serial.read();
    if (ch == '\r') continue;            // Windows / Serial Monitor may send \r\n
    if (ch == '\n') {
      lineBuf[lineLen] = '\0';
      if (lineTooLong) Serial.println("ERR,TOOLONG");
      else if (lineLen > 0) handleCommand(lineBuf);
      lineLen = 0;
      lineTooLong = false;
    } else if (lineLen < sizeof(lineBuf) - 1) {
      lineBuf[lineLen++] = ch;
    } else {
      lineTooLong = true;                // keep swallowing until the newline, then complain
    }
  }
}

// Split the line into the command word and its number, then dispatch on the word.
void handleCommand(char *line) {
  char *word = strtok(line, " \t");
  char *arg  = strtok(NULL, " \t");
  if (word == NULL) return;
  for (char *p = word; *p; p++) *p = toupper(*p);

  if (strcmp(word, "F") == 0) {
    if (arg == NULL) { Serial.println("ERR,RANGE"); return; }
    float mhz = atof(arg);
    if (mhz < 35.0 || mhz > 4400.0) { Serial.println("ERR,RANGE"); return; }
    freqMHz = mhz;
    adfProgram(freqMHz, powerStep, rfOn);    // new frequency = all six registers
    if (!lockedOrOff()) return;
    Serial.print("OK,F,");
    Serial.println(freqMHz, 3);

  } else if (strcmp(word, "P") == 0) {
    if (arg == NULL || strlen(arg) != 1 || arg[0] < '0' || arg[0] > '3') {
      Serial.println("ERR,RANGE"); return;
    }
    powerStep = arg[0] - '0';
    adfUpdateR4(powerStep, rfOn);            // power lives in R4 only
    if (!lockedOrOff()) return;
    Serial.print("OK,P,");
    Serial.println(powerStep);

  } else if (strcmp(word, "ON") == 0) {
    rfOn = true;
    adfUpdateR4(powerStep, rfOn);
    if (!adfWaitForLock(LOCK_TIMEOUT_MS)) {
      // An unlocked synthesizer drifts, so don't radiate: switch back off and say why.
      rfOn = false;
      adfUpdateR4(powerStep, rfOn);
      Serial.println("ERR,NOLOCK");
      return;
    }
    Serial.println("OK,ON");

  } else if (strcmp(word, "OFF") == 0) {
    // Turning RF off is always allowed and always OK, locked or not (it's the safe state).
    rfOn = false;
    adfUpdateR4(powerStep, rfOn);
    Serial.println("OK,OFF");

  } else if (strcmp(word, "R") == 0) {
    long n = (arg == NULL) ? 16 : atol(arg);
    if (n < 1 || n > MAX_AVG) { Serial.println("ERR,RANGE"); return; }
    float mv[4];
    for (uint8_t ch = 0; ch < 4; ch++) {
      mv[ch] = readChannelMv(PIN_DET[ch], (uint16_t)n, NULL);
    }
    Serial.print("DATA,");
    Serial.print(millis());
    for (uint8_t ch = 0; ch < 4; ch++) {
      Serial.print(',');
      Serial.print(mv[ch], 2);
    }
    Serial.println();

  } else if (strcmp(word, "L") == 0) {
    Serial.print("OK,L,");
    Serial.println(adfLocked() ? 1 : 0);

  } else if (strcmp(word, "?") == 0) {
    Serial.println("OK,HELP,F <MHz>|P <0-3>|ON|OFF|R <n>|L|?");

  } else {
    Serial.println("ERR,UNKNOWN");
  }
}

// After F or P: wait for lock. If it never locks, reply ERR,NOLOCK and (if RF was on) turn it
// off. Returns true when the caller should go on and reply OK.
// WHY: an unlocked synthesizer drifts in frequency, and your data would be garbage.
bool lockedOrOff() {
  if (adfWaitForLock(LOCK_TIMEOUT_MS)) return true;
  if (rfOn) {
    rfOn = false;
    adfUpdateR4(powerStep, rfOn);
  }
  Serial.println("ERR,NOLOCK");
  return false;
}

// ---------------------------------------------------------------------------------------------
// Type "R 16" with the analog pins grounded and get four values near 0 mV.
// (With no ADF4351 connected, F / P / ON reply ERR,NOLOCK; that's expected.)
