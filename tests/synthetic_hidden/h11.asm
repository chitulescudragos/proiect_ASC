.section .rodata
sir_a:  .asciz " arhitectura sistemelor!"
len_a = . - sir_a
sir_b:  .asciz " arhitectura sistemelor?"

.bss
buf1:   .space 64
buf2:   .space 16 * 4

.text
.globl main
main:
    cld

    # rep stosl to zero buf2
    movl $buf2, %edi
    xorl %eax, %eax
    movl $16, %ecx
    rep stosl

    # rep movsb to copy sir_a -> buf1
    movl $sir_a, %esi
    movl $buf1, %edi
    movl $len_a, %ecx
    rep movsb

    # repe cmpsb to find first difference between sir_a and sir_b
    movl $sir_a, %esi
    movl $sir_b, %edi
    movl $len_a, %ecx
    repe cmpsb

    # repne scasb to find NUL terminator in buf1
    movl $buf1, %edi
    xorl %eax, %eax
    movl $64, %ecx
    repne scasb

    # lodsb / stosb single step
    movl $sir_a, %esi
    movl $buf1, %edi
    lodsb
    stosb

    movl $1, %eax
    xorl %ebx, %ebx
    int $0x80
