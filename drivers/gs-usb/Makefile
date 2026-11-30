# gs_usb.c is drivers/net/can/usb/gs_usb.c from Linux stable v6.8.12, unmodified.
# The Thor kernel ships can/can_dev as modules but leaves CONFIG_CAN_GS_USB unset.
obj-m := gs_usb.o

all:
	$(MAKE) -C $(KERNEL_SRC) M=$(CURDIR)

clean:
	rm -f *.o *~ core .depend .*.cmd *.ko *.mod.c *.mod
	rm -f Module.markers Module.symvers modules.order
	rm -rf .tmp_versions
