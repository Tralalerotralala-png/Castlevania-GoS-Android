package org.gosrecomp.bootstrap;

/** Android key codes kept independent of framework classes for Java 8 tests. */
final class GamepadKeys {
    private static final int BACK = 4, BUTTON_SELECT = 109;
    private GamepadKeys() {}

    static int translate(int key, boolean fromGamepad) {
        return fromGamepad && key == BACK ? BUTTON_SELECT : key;
    }
}
