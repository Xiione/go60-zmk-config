{ firmware ? import ../src {} }:

let
  config = ./.;
  # PR36 selects the Cirque driver from zephyr.modules before adding extraModules.
  # Substitute it there so only the absolute-mode driver's bindings are loaded.
  zephyr = firmware.zephyr // {
    modules = firmware.zephyr.modules // {
      cirque-input-module = {
        src = {
          name = "cirque-input-module";
          outPath = ../modules/cirque-input-module;
        };
      };
    };
  };
  buildHalf = board: modules: firmware.zmk.override {
    inherit board zephyr;
    keymap = "${config}/${board}.keymap";
    kconfig = "${config}/${board}.conf";
    extraModules = [ ../modules/zmk-raw-touch ] ++ modules;
  };
  left = buildHalf "go60_lh" [ ../modules/zmk-raw-hid ../modules/zmk-hid-viz ];
  right = buildHalf "go60_rh" [];
in firmware.combine_uf2 left right "go60"
