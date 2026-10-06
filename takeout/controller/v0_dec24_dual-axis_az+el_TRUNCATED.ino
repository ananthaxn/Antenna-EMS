// NOTE: Google truncated this stored paste mid-way through updateDisplay() (elevation row).
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
#include <AccelStepper.h>
// ==========================================
//               PIN CONFIGURATION
// ==========================================
// --- AZIMUTH (Left Side) ---
#define AZ_CLK  2   // Encoder CLK
#define AZ_DT   4   // Encoder DT
#define AZ_SW   5   // Encoder Button
#define AZ_PUL  8   // Driver PUL+
#define AZ_DIR  9   // Driver DIR+
// --- ELEVATION (Right Side) ---
#define EL_CLK  3   // Encoder CLK
#define EL_DT   6   // Encoder DT
#define EL_SW   7   // Encoder Button
#define EL_PUL  10  // Driver PUL+
#define EL_DIR  11  // Driver DIR+
// ==========================================
//               SYSTEM TUNING
// ==========================================
// Calibration: 3200 steps / 360 degrees = 8.888
float stepsPerDegree = 8.888;
// Initialize Drivers
AccelStepper AzStepper(1, AZ_PUL, AZ_DIR);
AccelStepper ElStepper(1, EL_PUL, EL_DIR);
// Initialize LCD
LiquidCrystal_I2C lcd(0x27, 16, 2);
// Variables
long targetAzPos = 0;
long targetElPos = 0;
int lastAzClk;
int lastElClk;
// Timers for screen updates (prevents lag)
unsigned long lastScreenUpdate = 0;
unsigned long lastButtonCheck = 0;
void setup() {
    // 1. Setup LCD
    lcd.init();
    lcd.backlight();
    lcd.setCursor(0, 0);
    lcd.print("SYSTEM STARTING");
    delay(1000);
    lcd.clear();
    // 2. Setup Motors (TUNED FOR NEMA 17 & TB6600)
    // We use slower speeds to guarantee torque and prevent stalling.
    // AZIMUTH MOTOR
    AzStepper.setMaxSpeed(600);       // Max speed (Steps/sec)
    AzStepper.setAcceleration(300);   // Acceleration (Soft Start)
    AzStepper.setMinPulseWidth(100);  // CRITICAL: Makes signal "Fat" so driver sees it
    // ELEVATION MOTOR
    ElStepper.setMaxSpeed(600);
    ElStepper.setAcceleration(300);
    ElStepper.setMinPulseWidth(100);  // CRITICAL: Makes signal "Fat" so driver sees it
    // 3. Setup Inputs
    pinMode(AZ_CLK, INPUT);
    pinMode(AZ_DT, INPUT);
    pinMode(AZ_SW, INPUT_PULLUP);
    pinMode(EL_CLK, INPUT);
    pinMode(EL_DT, INPUT);
    pinMode(EL_SW, INPUT_PULLUP);
    // Read initial knob positions
    lastAzClk = digitalRead(AZ_CLK);
    lastElClk = digitalRead(EL_CLK);
    updateDisplay();
}
void loop() {
    // 1. MOVE MOTORS
    // This function must run thousands of times per second.
    // It checks if the motor needs to step and sends the pulse.
    AzStepper.run();
    ElStepper.run();
    // 2. READ INPUTS
    readKnobs();
    // 3. CHECK RESET BUTTONS (Every 50ms)
    if (millis() - lastButtonCheck > 50) {
        checkButtons();
        lastButtonCheck = millis();
    }
    // 4. UPDATE SCREEN (Every 200ms)
    // We don't update every loop because it slows down the motors.
    if (millis() - lastScreenUpdate > 200) {
        updateDisplay();
        lastScreenUpdate = millis();
    }
}
void readKnobs() {
    // --- AZIMUTH ---
    int azClk = digitalRead(AZ_CLK);
    if (azClk != lastAzClk && azClk == LOW) {
        if (digitalRead(AZ_DT) != azClk) {
            targetAzPos += stepsPerDegree; // CW (Right)
        } else {
            targetAzPos -= stepsPerDegree; // CCW (Left)
        }
        AzStepper.moveTo(targetAzPos);
    }
    lastAzClk = azClk;
    // --- ELEVATION ---
    int elClk = digitalRead(EL_CLK);
    if (elClk != lastElClk && elClk == LOW) {
        if (digitalRead(EL_DT) != elClk) {
            targetElPos += stepsPerDegree; // UP
        } else {
            targetElPos -= stepsPerDegree; // DOWN
        }
        ElStepper.moveTo(targetElPos);
    }
    lastElClk = elClk;
}
void checkButtons() {
    // Reset to 0 if button pressed
    if (digitalRead(AZ_SW) == LOW) {
        targetAzPos = 0;
        AzStepper.setCurrentPosition(0);
    }
    if (digitalRead(EL_SW) == LOW) {
        targetElPos = 0;
        ElStepper.setCurrentPosition(0);
    }
}
void updateDisplay() {
    // Calculate degrees
    float azSet = targetAzPos / stepsPerDegree;
    float azAct = AzStepper.currentPosition() / stepsPerDegree;
    float elSet = targetElPos / stepsPerDegree;
    float elAct = ElStepper.currentPosition() / stepsPerDegree;
    // --- ROW 0: AZIMUTH ---
    lcd.setCursor(0, 0);
    lcd.print("A");
    lcd.print(azSet, 0); // Target (No decimals)
    lcd.print((char)223);
    // Animation Arrow
    if (abs(azSet - azAct) > 1.0) {
        lcd.print("->");
    } else {
        lcd.print("==");
    }
    lcd.print(azAct, 1); // Actual (1 decimal)
    lcd.print("  ");     // Clear buffer
    // --- ROW 1: ELEVATION ---
    lcd.setCursor(0, 1);
    lcd.print("E");
    lcd.print(elSet, 0);
    lcd.print((char)223);
    if (abs(elSet - elAct) > 1.0) {
        lcd.print("->");
    } else {
        lcd.print("==");
    }
    lcd.print(elAct, 1);
    lcd.print("  ");
}
Give me the code for showing angle change on LCD and remove all code of driver and motor
I only need the code that shows the change in angle and on LCD
Dec 24, 2025, 3:51:29 PM IST
Here is the simplified code. I have removed the AccelStepper library, the motor configurations, and the motor movement logic.
This code now strictly reads the Rotary Encoders and updates the Angle value on the LCD.
Hardware Changes
Keep: The LCD connected to I2C.
Keep: The Rotary Encoders connected to Pins 2, 4, 5 (Azimuth) and 3, 6, 7 (Elevation).
Remove: The wires going to the Stepper Drivers (Pins 8, 9, 10, 11).
The Code
#include <Wire.h>
#include <LiquidCrystal_I2C.h>
// ==========================================
// PIN CONFIGURATION
// ==========================================
// --- AZIMUTH (Left Knob) ---
#define AZ_CLK 2 // Encoder CLK
#define AZ_DT 4 // Encoder DT
#define AZ_SW 5 // Encoder Button
// --- ELEVATION (Right Knob) ---
#define EL_CLK 3 // Encoder CLK
#define EL_DT 6 // Encoder DT
#define EL_SW 7 // Encoder Button
// ==========================================
// VARIABLES
// ==========================================
// Initialize LCD (Address 0x27, 16 columns, 2 rows)
LiquidCrystal_I2C lcd(0x27, 16, 2);
// Angle Tracking
float azAngle = 0.0;
float elAngle = 0.0;
// Encoder State Tracking
int lastAzClk;
int lastElClk;
// Timers
unsigned long lastScreenUpdate = 0;
unsigned long lastButtonCheck = 0;
void setup() {
    // 1. Setup LCD
    lcd.init();
    lcd.backlight();
    lcd.setCursor(0, 0);
    lcd.print("ANGLE MONITOR");
    delay(1000);
    lcd.clear();
    // 2. Setup Inputs
    pinMode(AZ_CLK, INPUT);
    pinMode(AZ_DT, INPUT);
    pinMode(AZ_SW, INPUT_PULLUP);
    pinMode(EL_CLK, INPUT);
    pinMode(EL_DT, INPUT);
    pinMode(EL_SW, INPUT_PULLUP);
    // Read initial knob positions
    lastAzClk = digitalRead(AZ_CLK);
    lastElClk = digitalRead(EL_CLK);
    updateDisplay();
}
void loop() {
    // 1. READ KNOBS (Run as fast as possible)
    readKnobs();
    // 2. CHECK RESET BUTTONS (Every 50ms)
    if (millis() - lastButtonCheck > 50) {
        checkButtons();
        lastButtonCheck = millis();
    }
    // 3. UPDATE SCREEN (Every 100ms - faster than before since no motors)
    if (millis() - lastScreenUpdate > 100) {
        updateDisplay();
        lastScreenUpdate = millis();
    }
}
void readKnobs() {
    // --- AZIMUTH KNOB ---
    int azClk = digitalRead(AZ_CLK);
    if (azClk != lastAzClk && azClk == LOW) {
        // 1 Click = 1.0 Degree change (You can change this value)
        if (digitalRead(AZ_DT) != azClk) {
            azAngle += 1.0; // Clockwise
        } else {
            azAngle -= 1.0; // Counter-Clockwise
        }
    }
    lastAzClk = azClk;
    // --- ELEVATION KNOB ---
    int elClk = digitalRead(EL_CLK);
    if (elClk != lastElClk && elClk == LOW) {
        // 1 Click = 1.0 Degree change
        if (digitalRead(EL_DT) != elClk) {
            elAngle += 1.0; // Up
        } else {
            elAngle -= 1.0; // Down
        }
    }
    lastElClk = elClk;
}
void checkButtons() {
    // Reset angles to 0 if button pressed
    if (digitalRead(AZ_SW) == LOW) {
        azAngle = 0.0;
    }
    if (digitalRead(EL_SW) == LOW) {
        elAngle = 0.0;
    }
}
void updateDisplay() {
    // --- ROW 0: AZIMUTH ---
    lcd.setCursor(0, 0);
    lcd.print("AZ Angle: ");
    lcd.print(azAngle, 1); // Print with 1 decimal place
    lcd.print((char)223); // Degree symbol
    lcd.print(" "); // Clear leftover characters
    // --- ROW 1: ELEVATION ---
    lcd.setCursor(0, 1);
    lcd.print("EL Angle: ");
    lcd.print(elAngle, 1);
    lcd.print((char)223);
    lcd.print(" "); // Clear leftover characters
}
Key Changes Made:
Removed AccelStepper: The libraries and objects related to motor control are gone.
Simplified Logic: Instead of calculating "Steps" and converting them to degrees later, I now simply add or subtract 1.0 degree directly to the azAngle and elAngle variables inside readKnobs().
Cleaned Display: The display no longer shows "Target -> Actual". It simply shows "AZ Angle" and "EL Angle".
Next Step: Would you like me to adjust the sensitivity (how many degrees the number changes per click) or add a limit so the angles don't go below 0 or above 360?
