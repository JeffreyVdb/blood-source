#include "sqlite3.h"
#include <stddef.h>
int csq_version(void){ return sqlite3_libversion_number(); }
