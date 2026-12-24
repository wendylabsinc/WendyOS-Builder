// SPDX-License-Identifier: GPL-2.0-only
//
// Trivial out-of-tree module used to validate the WendyOS driver add-on pipeline
// (compile -> sysext .raw -> merge -> depmod -> modprobe) end to end, without
// needing real accelerator hardware. Stand-in for a vendor driver.

#include <linux/fs.h>
#include <linux/module.h>
#include <linux/init.h>
#include <linux/miscdevice.h>

static const struct file_operations wendyos_hello_fops = {
	.owner = THIS_MODULE,
};

static struct miscdevice wendyos_hello_dev = {
	.minor = MISC_DYNAMIC_MINOR,
	.name = "wendyos_hello",
	.fops = &wendyos_hello_fops,
};

static int __init wendyos_hello_init(void)
{
	int ret = misc_register(&wendyos_hello_dev);

	if (ret)
		return ret;
	pr_info("wendyos_hello: driver add-on loaded (sysext pipeline OK)\n");
	return 0;
}

static void __exit wendyos_hello_exit(void)
{
	misc_deregister(&wendyos_hello_dev);
	pr_info("wendyos_hello: driver add-on unloaded\n");
}

module_init(wendyos_hello_init);
module_exit(wendyos_hello_exit);

MODULE_LICENSE("GPL v2");
MODULE_DESCRIPTION("WendyOS sysext driver-pipeline self-test module");
MODULE_AUTHOR("WendyOS");
