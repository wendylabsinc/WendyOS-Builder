# gs_usb.c is the L4T kernel's own copy (nv-tegra linux-noble 78272943).
# The Thor kernel ships can/can_dev as modules but leaves CONFIG_CAN_GS_USB unset.
obj-m := gs_usb.o

all:
	$(MAKE) -C $(KERNEL_SRC) M=$(CURDIR)

clean:
	rm -f *.o *~ core .depend .*.cmd *.ko *.mod.c *.mod
	rm -f Module.markers Module.symvers modules.order
	rm -rf .tmp_versions
