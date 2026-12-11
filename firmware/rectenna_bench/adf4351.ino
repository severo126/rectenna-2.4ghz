// adf4351.ino — program the ADF4351 synthesizer over SPI so it outputs a clean 2.4 GHz wave.
//
// WHY THIS IS INTERESTING: the ADF4351 is a phase-locked loop (PLL). Inside is a voltage-
// controlled oscillator (VCO) running at 2.2 to 4.4 GHz. A divider counts its cycles down and a
// phase detector compares them with a slow, very stable crystal (the reference). If the VCO
// drifts, the error nudges it back. So your 2.4 GHz is as stable as a cheap 25 MHz crystal.
//   Analogy: a fast runner (VCO) who must step on every 96th line of a track while a metronome
//   (the crystal) ticks. Fall behind the metronome and you speed up; get ahead and you slow down.
//
// It is configured by writing six 32-bit registers, R0 to R5. The bit layouts below follow the
// "Register Maps" section of the Analog Devices ADF4351 datasheet.
//
// ---------------------------------------------------------------------------------------------
// STEP 1. Reference frequency.
// ---------------------------------------------------------------------------------------------
const uint32_t F_REF_KHZ = 25000;       // 25 MHz reference crystal on the board
//
// ---------------------------------------------------------------------------------------------
// STEP 2. Frequency maths.
// ---------------------------------------------------------------------------------------------
//   f_PFD  = f_REF × (1 + D) / ( R × (1 + T) )     (D = doubler, T = divide-by-2, R = counter)
//   f_VCO  = (INT + FRAC / MOD) × f_PFD
//   f_OUT  = f_VCO / (RF divider: 1, 2, 4 ... 64)
//
// Choices: D = 0, T = 0, R = 1, so f_PFD = 25 MHz.
//   2400 MHz: divider 1 (2.4 GHz is already inside the 2.2-4.4 GHz VCO range),
//             N = 2400 / 25 = 96 exactly -> INT = 96, FRAC = 0 (MOD = 2, unused).
//   2437 MHz: N = 97.48 -> INT = 97, FRAC/MOD = 12/25 (12 MHz left over / 25 MHz).
// The maths is done in whole kHz with 32-bit integers: no float rounding surprises.
const uint8_t  REF_DOUBLER = 0;          // D
const uint8_t  REF_DIV2    = 0;          // T
const uint16_t R_COUNTER   = 1;          // R (10 bits, 1..1023)
const uint32_t F_PFD_KHZ   = F_REF_KHZ * (1 + REF_DOUBLER) / (R_COUNTER * (1 + REF_DIV2));
const uint16_t MOD_MAX     = 4095;       // MOD and FRAC are 12-bit fields

// Band select clock: f_PFD / divider must be <= 125 kHz. 25 MHz / 200 = 125 kHz exactly.
const uint8_t BAND_SEL_DIV = (F_PFD_KHZ + 124) / 125;   // = 200 (8-bit field, 1..255)

// Charge pump: 0111 = 2.50 mA with the usual 5.1 kOhm R_SET (eval-board default).
const uint8_t CP_CURRENT = 7;

// Results of the frequency calculation, kept so R4 can be re-sent alone.
uint16_t pllInt, pllFrac, pllMod;
uint8_t  rfDivSel;                       // 0..6 -> divide by 1, 2, 4 ... 64

uint16_t gcd16(uint16_t a, uint16_t b) {
  while (b) { uint16_t t = a % b; a = b; b = t; }
  return a;
}

// Any f_OUT from 35 to 4400 MHz: smallest divider that puts f_VCO in 2200-4400 MHz,
// then INT, FRAC, MOD with f_VCO = (INT + FRAC/MOD) * f_PFD.
void adfCalcFrequency(float mhz) {
  uint32_t fOutKHz = (uint32_t)(mhz * 1000.0 + 0.5);
  rfDivSel = 0;
  while (rfDivSel < 6 && (fOutKHz << rfDivSel) < 2200000UL) rfDivSel++;
  uint32_t fVcoKHz = fOutKHz << rfDivSel;

  pllInt = fVcoKHz / F_PFD_KHZ;
  uint32_t rem = fVcoKHz % F_PFD_KHZ;    // < 25000, fits 16 bits
  if (rem == 0) {
    pllFrac = 0;
    pllMod  = 2;                         // MOD must be >= 2 even when FRAC = 0
  } else {
    uint16_t g = gcd16((uint16_t)rem, (uint16_t)F_PFD_KHZ);
    pllFrac = rem / g;
    pllMod  = F_PFD_KHZ / g;
    if (pllMod > MOD_MAX) {              // not exact: nearest step with the finest MOD
      pllMod  = MOD_MAX;
      pllFrac = (uint16_t)((rem * MOD_MAX + F_PFD_KHZ / 2) / F_PFD_KHZ);
      if (pllFrac >= MOD_MAX) { pllFrac = 0; pllInt++; }
      if (pllFrac == 0) pllMod = 2;      // rounded onto a whole N: integer mode after all
    }
  }
}
//
// ---------------------------------------------------------------------------------------------
// STEP 3. Build each register.
// ---------------------------------------------------------------------------------------------
// The bottom 3 bits of each register are its address (control bits): R0 ends in 000, R1 in 001...
//
// Bit positions are from the datasheet's register maps (Figures 24-29, Rev. A).
// INTEGER-N vs FRAC-N: when FRAC = 0 the datasheet wants LDF = 1, LDP = 1 (6 ns) and ABP = 1
// (3 ns), which gives a cleaner lock; otherwise LDF = 0, LDP = 0 and ABP = 0.
bool fracMode() { return pllFrac != 0; }

uint32_t adfR0() {
  return ((uint32_t)pllInt << 15)        // DB30:DB15 INT (16 bits; min 75 with 8/9, 23 with 4/5)
       | ((uint32_t)pllFrac << 3)        // DB14:DB3  FRAC
       | 0x0;
}

uint32_t adfR1() {
  uint32_t fVcoKHz = (uint32_t)pllInt * F_PFD_KHZ;
  uint32_t prescaler = (fVcoKHz > 3600000UL) ? 1 : 0;   // 1 = 8/9 (needed above 3.6 GHz), 0 = 4/5
  return (prescaler << 27)               // DB27 prescaler
       | (1UL << 15)                     // DB26:DB15 phase value = 1 (datasheet recommendation)
       | ((uint32_t)pllMod << 3)         // DB14:DB3 MOD
       | 0x1;
}

uint32_t adfR2() {
  uint32_t ldf = fracMode() ? 0 : 1;
  uint32_t ldp = fracMode() ? 0 : 1;
  return (0UL << 29)                     // DB30:DB29 low-noise mode
       | (6UL << 26)                     // DB28:DB26 MUXOUT = 110 digital lock detect -> D2
       | ((uint32_t)REF_DOUBLER << 25)   // DB25 reference doubler
       | ((uint32_t)REF_DIV2 << 24)      // DB24 reference divide-by-2
       | ((uint32_t)R_COUNTER << 14)     // DB23:DB14 R counter
       | (0UL << 13)                     // DB13 double buffer off
       | ((uint32_t)CP_CURRENT << 9)     // DB12:DB9 charge pump current
       | (ldf << 8)                      // DB8 LDF (lock detect function)
       | (ldp << 7)                      // DB7 LDP (lock detect precision)
       | (1UL << 6)                      // DB6 PD polarity positive (passive loop filter)
       | 0x2;                            // DB5 power-down, DB4 CP 3-state, DB3 reset all 0
}

uint32_t adfR3() {
  uint32_t abp = fracMode() ? 0 : 1;
  return (abp << 22)                     // DB22 antibacklash pulse width
       | (0UL << 15)                     // DB16:DB15 clock divider mode off
       | (150UL << 3)                    // DB14:DB3 clock divider value (unused when mode off)
       | 0x3;
}

uint32_t adfR4(uint8_t powerStep, bool rfOn) {
  return (1UL << 23)                     // DB23 feedback from the VCO fundamental
       | ((uint32_t)rfDivSel << 20)      // DB22:DB20 RF divider select
       | ((uint32_t)BAND_SEL_DIV << 12)  // DB19:DB12 band select clock divider
       | (0UL << 11)                     // DB11 VCO powered up
       | (0UL << 10)                     // DB10 mute-till-lock off
       | (0UL << 8)                      // DB9 AUX select, DB8 AUX output disabled
       | ((rfOn ? 1UL : 0UL) << 5)       // DB5 RF output enable
       | ((uint32_t)(powerStep & 3) << 3) // DB4:DB3 output power 00 = -4 ... 11 = +5 dBm
       | 0x4;
}

uint32_t adfR5() {
  return (1UL << 22)                     // DB23:DB22 LD pin mode = 01 digital lock detect
       | (3UL << 19)                     // DB20:DB19 reserved, must be 11
       | 0x5;
}
//
// ---------------------------------------------------------------------------------------------
// STEP 4. Send them over SPI.
// ---------------------------------------------------------------------------------------------
void adfBegin() {
  pinMode(PIN_LE, OUTPUT);               // D10 is also the hardware SS pin: OUTPUT keeps SPI master
  digitalWrite(PIN_LE, LOW);
  pinMode(PIN_LD, INPUT);
  SPI.begin();
}

void adfWrite(uint32_t reg) {
  SPI.beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));
  digitalWrite(PIN_LE, LOW);
  SPI.transfer((uint8_t)(reg >> 24));
  SPI.transfer((uint8_t)(reg >> 16));
  SPI.transfer((uint8_t)(reg >> 8));
  SPI.transfer((uint8_t)reg);
  digitalWrite(PIN_LE, HIGH);            // rising edge latches the 32 bits
  delayMicroseconds(1);
  digitalWrite(PIN_LE, LOW);
  SPI.endTransaction();
}

void adfProgram(float mhz, uint8_t powerStep, bool rfOn) {
  adfCalcFrequency(mhz);
  adfWrite(adfR5());
  adfWrite(adfR4(powerStep, rfOn));
  adfWrite(adfR3());
  adfWrite(adfR2());
  adfWrite(adfR1());
  adfWrite(adfR0());                     // last: starts VCO band selection
}
//
// ---------------------------------------------------------------------------------------------
// STEP 5. Lock detect and on/off.
// ---------------------------------------------------------------------------------------------
bool adfLocked() {
  return digitalRead(PIN_LD) == HIGH;
}

bool adfWaitForLock(unsigned long timeoutMs) {
  unsigned long t0 = millis();
  delay(1);                              // give band selection a moment to start
  while (millis() - t0 < timeoutMs) {
    if (adfLocked()) {
      delay(1);                          // and stay locked: re-check once
      if (adfLocked()) return true;
    }
  }
  return false;
}

// Power and on/off both live in R4, so either change re-sends only R4.
void adfUpdateR4(uint8_t powerStep, bool rfOn) {
  adfWrite(adfR4(powerStep, rfOn));
}
//
// ---------------------------------------------------------------------------------------------
// SAFETY: never connect a receive detector directly to the ADF4351 output with a cable at +5 dBm
//   without checking the diode's maximum input power in its datasheet first.
