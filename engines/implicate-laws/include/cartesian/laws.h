/* Laws from data: a ranked list of formulas for a trajectory, a field, points of a function or of a curve.
 *
 * C interface of the C++ engine. The method and its reference in Python are in research-ai/cartesian_ai/hybrid.py; both read the
 * same state file, which hybrid_state.py trains. No external libraries, no threads, no global state: a state may be used by
 * several threads at once, a result belongs to its caller.
 *
 * Functions that return a pointer return NULL on failure and write a message to `error` (always terminated, may be NULL).
 * A cancelled call returns NULL with the message "cancelled".
 */
#ifndef CARTESIAN_LAWS_H
#define CARTESIAN_LAWS_H

#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct cartesian_laws_state cartesian_laws_state;
typedef struct cartesian_laws_result cartesian_laws_result;

/* Called between fits with the share of the work that is done, from 0 to 1. Return 0 to cancel. */
typedef int (*cartesian_laws_progress)(double done, void* user);

typedef struct {
    int keep;                /* laws in the result; 0: 10 */
    double weight;           /* of the proposals, in [0, 1); used only if there are proposals */
    double rounding;         /* standard deviation of the rounding of the data; 0: 5 decimals, as in the corpora */
    const char* proposals;   /* NULL, or lines written by hybrid.proposal_lines in Python */
    cartesian_laws_progress progress; /* may be NULL */
    void* user;
} cartesian_laws_options;

typedef struct {
    const char* structure;   /* name of the structure, C for a constant */
    const char* origin;      /* training, terms, library or proposal */
    const char* formula;     /* with the constants of the fit */
    double score;            /* J: smaller is better; only differences have a meaning */
    double misfit;           /* field: unexplained fraction; otherwise root mean square residual in the units of the data */
    double log_prior;
    const double* constants;
    int constant_count;
    int proposed;            /* 1 if a proposal named this structure */
    double explained;        /* share of the variation of the data that the law explains, at most 1. Show it beside the formula */
    double chi_squared;      /* per degree of freedom, near 1 for a right law; NaN without uncertainties */
} cartesian_law;

/* A measured point without which another law or a much better fit would result. The data are not changed. */
typedef struct {
    int index;               /* in the order of the input */
    double x, y;
    const char* structure;   /* the first law without this point */
    const char* formula;
} cartesian_laws_point;

/* Fills in the defaults: 10 laws, weight 1/2, rounding of 5 decimals, no proposals. */
void cartesian_laws_defaults(cartesian_laws_options* options);

cartesian_laws_state* cartesian_laws_state_read(const char* text, size_t size, char* error, size_t error_size);
void cartesian_laws_state_free(cartesian_laws_state* state);

/* Positions q and momenta p at 8 or more increasing times t: H = p^2/2 + V(q), so p = dq/dt in the units of q and t. The time of the
 * calculation grows in proportion to n. */
cartesian_laws_result* cartesian_laws_trajectory(const cartesian_laws_state* state, int n, const double* t, const double* q, const double* p,
                                                 const cartesian_laws_options* options, char* error, size_t error_size);

/* u on a grid: values[row * nx + column], rows in time, columns in space, at least 33 of each. */
cartesian_laws_result* cartesian_laws_field(const cartesian_laws_state* state, int nt, int nx, double dt, double dx, const double* values,
                                            const cartesian_laws_options* options, char* error, size_t error_size);

/* The field of a corpus record: an 8-bit image without scale and n points (x, t, u) that give the window and the scale. */
cartesian_laws_result* cartesian_laws_raster_field(const cartesian_laws_state* state, int nt, int nx, const unsigned char* raster, int n,
                                                   const double* xtu, const cartesian_laws_options* options, char* error, size_t error_size);

/* kind "function": y = f(x); "derivative": y = f(x), the answer is f'(x); "curve": points on F(x, y) = 0. In the units of the
 * corpora and exact up to `rounding`; for measured pairs with noise use cartesian_laws_measured. */
cartesian_laws_result* cartesian_laws_points(const cartesian_laws_state* state, const char* kind, int n, const double* x, const double* y,
                                             const cartesian_laws_options* options, char* error, size_t error_size);

/* 5 or more measured pairs in any units and order, with any spacing. sigma: standard uncertainties of y, or NULL if unknown. Of more than
 * 500 pairs an even choice of 500 is used to compare the structures; the last fit takes all. */
cartesian_laws_result* cartesian_laws_measured(const cartesian_laws_state* state, int n, const double* x, const double* y, const double* sigma,
                                               const cartesian_laws_options* options, char* error, size_t error_size);

int cartesian_laws_count(const cartesian_laws_result* result);
/* Returns 1 and fills `law`; its pointers live as long as the result. 0 if there is no law with this index. */
int cartesian_laws_get(const cartesian_laws_result* result, int index, cartesian_law* law);
/* Number of laws that the data do not separate from the best, the best included. It can be larger than the list. */
int cartesian_laws_close(const cartesian_laws_result* result);
/* 1 if the first law describes the data, 0 if its deviations are too large or follow a pattern, or if there is no law. An application
 * must not present the first law as a result when this is 0. */
int cartesian_laws_described(const cartesian_laws_result* result);
/* Returns 1 and fills `point` if one measured point decides the result; its pointers live as long as the result. */
int cartesian_laws_suspect(const cartesian_laws_result* result, cartesian_laws_point* point);
/* Sentences for the user, the gravest first: the first law does not describe the data, one point decides, few points, laws that cannot be
 * told apart. "" if there is nothing to say. */
const char* cartesian_laws_notice(const cartesian_laws_result* result);
/* The variable of the laws is x - offset. Not zero only for measured pairs far from zero, such as years. */
double cartesian_laws_offset(const cartesian_laws_result* result);
int cartesian_laws_fitted(const cartesian_laws_result* result);
int cartesian_laws_unused_proposals(const cartesian_laws_result* result);
/* The whole result as one line of JSON. */
const char* cartesian_laws_json(const cartesian_laws_result* result);

/* The same facts as in the notice, as bits. Each bit is a condition of its own; the notice names only the gravest of some. */
enum {
    CARTESIAN_LAWS_NONE = 1,              /* no law could be fitted */
    CARTESIAN_LAWS_EXCESS = 2,            /* the deviations are larger than the given uncertainties allow */
    CARTESIAN_LAWS_BEYOND_ROUNDING = 4,   /* points of the corpora: the deviations are larger than the rounding */
    CARTESIAN_LAWS_UNEXPLAINED = 8,       /* other kinds than measured pairs: less than 90 % explained */
    CARTESIAN_LAWS_PATTERN = 16,          /* neighbouring deviations are correlated */
    CARTESIAN_LAWS_CONSTANT = 32,         /* measured pairs: the first law is a constant */
    CARTESIAN_LAWS_LITTLE_EXPLAINED = 64, /* measured pairs: less than 90 % explained, and no constant */
    CARTESIAN_LAWS_FEW_POINTS = 128,
    CARTESIAN_LAWS_NOT_SEPARATED = 256,   /* cartesian_laws_close is more than 1 */
    CARTESIAN_LAWS_MORE_CLOSE = 512,      /* and it can be larger still */
    CARTESIAN_LAWS_SUSPECT = 1024,        /* cartesian_laws_suspect names a point */
    CARTESIAN_LAWS_SUSPECT_SAME = 2048    /* without that point the first law has the same structure */
};
/* `cartesian_laws_described` is 1 exactly if none of the bits 1, 2, 4, 8 and 16 is set. */
unsigned cartesian_laws_signs(const cartesian_laws_result* result);

/* Measured pairs: a law as text. Index -1 is the first law without the suspected point, which has no LETTERS. "" if there is none. */
enum {
    CARTESIAN_LAWS_SHOWN = 0,   /* 6 digits, as `formula`, or as many as the curve needs to stay where it is: (x - 1700000195) and not
                                   (x - 1.7e+09), 10000123.4 + 2*sin(x) and not 1.00001e+07 + 2*sin(x) */
    CARTESIAN_LAWS_PRECISE = 1, /* constants and offset read back to the same double-precision numbers */
    CARTESIAN_LAWS_LETTERS = 2  /* the same with {0}, {1} and so on in the place of constants[0], constants[1] and so on */
};
const char* cartesian_laws_text(const cartesian_laws_result* result, int index, int text);

/* Measured pairs: y - f(x) for the law with this index at n points, divided by sigma unless it is NULL. Returns 1, or 0 if there is no such
 * law or no memory. Give it the points of the search: if a divisor other than x changes its sign between the points, all values are NaN. */
int cartesian_laws_residuals(const cartesian_laws_result* result, int index, int n, const double* x, const double* y, const double* sigma,
                             double* residuals);

void cartesian_laws_result_free(cartesian_laws_result* result);

#ifdef __cplusplus
}
#endif

#endif
