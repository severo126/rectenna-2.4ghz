// detector.ino — read the rectennas' DC output voltages accurately with the Arduino's ADC.
//
// WHY THIS NEEDS CARE: from file 01 your DC outputs will be roughly 0.1 to 50 millivolts.
// The Uno's ADC has 10 bits over its reference. With the default 5 V reference one count is
// about 4.9 mV, so a 2 mV signal is literally invisible. Three tricks fix that.
//
// ---------------------------------------------------------------------------------------------
// STEP 1. Use the internal 1.1 V reference.
// ---------------------------------------------------------------------------------------------
// CALIBRATE: ADC_VREF_MV = 1100 is the nominal value. After the battery test, set it to
//   (multimeter mV) * 1024 / (raw counts), and set ADC_VREF in config.py to match.
const float ADC_VREF_MV   = 1100.0;     // mV, internal reference (real chip: 1000 to 1200)
const float MV_PER_COUNT  = ADC_VREF_MV / 1024.0;   // about 1.07 mV per count
const uint8_t SETTLE_READS = 10;        // readings thrown away after switching the reference

void detectorBegin() {
  analogReference(INTERNAL);            // 1.1 V bandgap on the ATmega328P
  for (uint8_t i = 0; i < SETTLE_READS; i++) {
    analogRead(PIN_DET[0]);             // the reference cap (AREF pin) charges up meanwhile
    delay(2);
  }
}
//
// ---------------------------------------------------------------------------------------------
// STEP 2. Average many samples (oversampling).
// ---------------------------------------------------------------------------------------------
//
// readChannelMv(): mean of n readings in mV; if stdMv isn't NULL it also gets the standard
// deviation in mV. (The DATA line carries the means only; 03_sweep_logger.py gets its error bars
// from repeated OFF/ON pairs, which also catch slow drift.)
// Includes the dummy read from STEP 3, so call it once per channel.
float readChannelMv(uint8_t pin, uint16_t n, float *stdMv) {
  analogRead(pin);                       // dummy read: see STEP 3
  uint32_t sum = 0, sumSq = 0;           // 1024 x 1023^2 still fits 32 bits
  for (uint16_t i = 0; i < n; i++) {
    uint16_t c = analogRead(pin);
    sum   += c;
    sumSq += (uint32_t)c * c;
  }
  float mean = (float)sum / n;
  if (stdMv != NULL) {
    float var = (n > 1) ? ((float)sumSq - (float)sum * mean) / (n - 1) : 0.0;
    *stdMv = (var > 0 ? sqrt(var) : 0.0) * MV_PER_COUNT;
  }
  return mean * MV_PER_COUNT;
}
//
// ---------------------------------------------------------------------------------------------
// STEP 3. Mind the source impedance.
// ---------------------------------------------------------------------------------------------
// The ADC charges a small internal capacitor each time it samples. The datasheet wants the
// thing driving it to have under ~10 kΩ impedance. Your detector output, with a 47 kΩ or
// 100 kΩ load, is a weak source.
//
// ---------------------------------------------------------------------------------------------
// STEP 4. Subtract the zero.
// ---------------------------------------------------------------------------------------------
// (The laptop does this tare itself with OFF / R / ON / R, so the sweep logs both raw numbers.
// This on-board version is here for quick checks from the Serial Monitor or your own code.)
void readOnMinusOff(uint16_t n, float diffMv[4]) {
  float offMv[4];
  adfUpdateR4(powerStep, false);
  delay(100);                            // let the detector's output cap discharge
  for (uint8_t ch = 0; ch < 4; ch++) offMv[ch] = readChannelMv(PIN_DET[ch], n, NULL);
  adfUpdateR4(powerStep, true);
  delay(100);                            // and charge up again
  for (uint8_t ch = 0; ch < 4; ch++) diffMv[ch] = readChannelMv(PIN_DET[ch], n, NULL) - offMv[ch];
  adfUpdateR4(powerStep, rfOn);          // leave RF as it was
}
//
// ---------------------------------------------------------------------------------------------
// some millivolts. Your ON−OFF reading should be in the same ballpark (within a factor of a few;
// antenna mismatch and orientation are big effects). Rotate the receive antenna 90°: the
// reading should drop a lot. That's polarization, and it proves you're seeing the 2.4 GHz wave.
